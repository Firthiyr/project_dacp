import json
import time
from decimal import Decimal
from unittest.mock import MagicMock, patch
import stripe
from django.test import TestCase, override_settings
from django.urls import reverse
from cart.models import Cart, CartItem
from main.models import Category, Product, ProductSize, Size
from orders.models import Order, OrderItem
from users.models import CustomUser
from .models import ProcessedStripeEvent


TEST_SETTINGS = dict(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    STRIPE_SECRET_KEY="sk_test_dummy",
    STRIPE_WEBHOOK_SECRET="whsec_test_secret",
    SITE_URL="http://127.0.0.1:8000",
)


def make_user(email, first_name="Test", last_name="User", password="StrongPassword123!"):
    user = CustomUser(email=email, first_name=first_name, last_name=last_name)
    user.set_password(password)
    user.save()
    return user


def sign_stripe_payload(payload_str, secret="whsec_test_secret"):
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{payload_str}"
    signature = stripe.WebhookSignature._compute_signature(signed_payload, secret)
    return f"t={timestamp},v1={signature}"


@override_settings(**TEST_SETTINGS)
class PaymentSecurityTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.other = make_user("other@example.com")
        self.category = Category.objects.create(name="Jackets", slug="jackets")
        self.size = Size.objects.create(name="M")
        self.product = Product.objects.create(
            name="Test Jacket",
            slug="test-jacket",
            category=self.category,
            color="Black",
            price=Decimal("1000.00"),
            description="desc",
            main_image="products/test.jpg",
        )
        self.product_size = ProductSize.objects.create(
            product=self.product,
            size=self.size,
            stock=5,
        )

    def _create_order(self, user, status="pending", quantity=2):
        order = Order.objects.create(
            user=user,
            first_name=user.first_name,
            last_name=user.last_name,
            email=user.email,
            total_price=self.product.price * quantity,
            status=status,
            payment_provider="stripe",
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            size=self.product_size,
            quantity=quantity,
            price=self.product.price,
        )
        return order

    def _webhook_event(self, event_id, order, payment_status="paid", amount_total=None, currency="uah", payment_intent="pi_test_123"):
        if amount_total is None:
            amount_total = int(order.total_price * 100)
        return {
            "id": event_id,
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_test_123",
                    "payment_status": payment_status,
                    "currency": currency,
                    "amount_total": amount_total,
                    "payment_intent": payment_intent,
                    "metadata": {"order_id": str(order.id)},
                }
            },
        }

    # --- C-01: stripe_cancel IDOR & state-changing GET ---
    def test_cancel_requires_login(self):
        order = self._create_order(self.owner, status="processing", quantity=2)
        response = self.client.get(reverse("payment:stripe_cancel"), {"order_id": order.id})
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "processing")
        self.assertEqual(self.product_size.stock, 5)

    def test_cancel_blocks_other_user_idor(self):
        order = self._create_order(self.owner, status="processing", quantity=2)
        self.client.force_login(self.other)
        response = self.client.get(reverse("payment:stripe_cancel"), {"order_id": order.id})
        self.assertEqual(response.status_code, 404)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "processing")
        self.assertEqual(self.product_size.stock, 5)

    def test_cancel_does_not_cancel_paid_order_or_restore_stock(self):
        order = self._create_order(self.owner, status="processing", quantity=2)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("payment:stripe_cancel"), {"order_id": order.id})
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "processing")
        self.assertEqual(self.product_size.stock, 5)

    def test_cancel_get_is_read_only_for_pending_order(self):
        order = self._create_order(self.owner, status="pending", quantity=2)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("payment:stripe_cancel"), {"order_id": order.id})
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")

    # --- H-01: stripe_success IDOR & payment_status ---
    @patch("payment.views.stripe.checkout.Session.retrieve")
    def test_success_blocks_other_user_idor(self, mock_retrieve):
        order = self._create_order(self.owner, status="processing", quantity=1)
        mock_session = MagicMock()
        mock_session.payment_status = "paid"
        mock_session.metadata = {"order_id": str(order.id)}
        mock_retrieve.return_value = mock_session

        self.client.force_login(self.other)
        response = self.client.get(reverse("payment:stripe_success"), {"session_id": "cs_test_1"})
        self.assertEqual(response.status_code, 404)

    @patch("payment.views.stripe.checkout.Session.retrieve")
    def test_success_unpaid_session_does_not_clear_cart(self, mock_retrieve):
        order = self._create_order(self.owner, status="pending", quantity=1)
        mock_session = MagicMock()
        mock_session.payment_status = "unpaid"
        mock_session.metadata = {"order_id": str(order.id)}
        mock_retrieve.return_value = mock_session

        self.client.force_login(self.owner)
        session = self.client.session
        session.save()
        cart = Cart.objects.create(session_key=session.session_key)
        CartItem.objects.create(
            cart=cart, product=self.product, product_size=self.product_size, quantity=1
        )

        response = self.client.get(reverse("payment:stripe_success"), {"session_id": "cs_test_unpaid"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(cart.items.count(), 1)

    # --- C-02: stripe_webhook signature, idempotency, status/amount checks ---
    @override_settings(STRIPE_WEBHOOK_SECRET="")
    def test_webhook_missing_secret_returns_500_cleanly(self):
        response = self.client.post(
            reverse("payment:stripe_webhook"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 500)

    def test_webhook_invalid_signature_returns_400(self):
        order = self._create_order(self.owner, status="pending", quantity=1)
        payload = json.dumps(self._webhook_event("evt_bad_sig", order))
        response = self.client.post(
            reverse("payment:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="t=123,v1=deadbeef",
        )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")

    def test_webhook_is_idempotent_on_duplicate_event(self):
        order = self._create_order(self.owner, status="pending", quantity=2)
        payload = json.dumps(self._webhook_event("evt_dup_1", order))
        sig = sign_stripe_payload(payload)

        r1 = self.client.post(
            reverse("payment:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sig,
        )
        r2 = self.client.post(
            reverse("payment:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sig,
        )

        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "processing")
        self.assertEqual(self.product_size.stock, 3)
        self.assertEqual(ProcessedStripeEvent.objects.filter(event_id="evt_dup_1").count(), 1)

    def test_webhook_does_not_overwrite_shipped_order(self):
        order = self._create_order(self.owner, status="shipped", quantity=2)
        payload = json.dumps(self._webhook_event("evt_shipped_1", order))
        sig = sign_stripe_payload(payload)

        response = self.client.post(
            reverse("payment:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sig,
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "shipped")
        self.assertEqual(self.product_size.stock, 5)

    def test_webhook_ignores_unpaid_session(self):
        order = self._create_order(self.owner, status="pending", quantity=2)
        payload = json.dumps(self._webhook_event("evt_unpaid_1", order, payment_status="unpaid"))
        sig = sign_stripe_payload(payload)

        response = self.client.post(
            reverse("payment:stripe_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sig,
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "pending")
        self.assertEqual(self.product_size.stock, 5)

    def test_webhook_rejects_amount_or_currency_mismatch(self):
        order = self._create_order(self.owner, status="pending", quantity=2)
        bad_amount_payload = json.dumps(self._webhook_event("evt_bad_amt", order, amount_total=100))
        r1 = self.client.post(
            reverse("payment:stripe_webhook"),
            data=bad_amount_payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sign_stripe_payload(bad_amount_payload),
        )
        self.assertEqual(r1.status_code, 400)

        bad_currency_payload = json.dumps(self._webhook_event("evt_bad_cur", order, currency="usd"))
        r2 = self.client.post(
            reverse("payment:stripe_webhook"),
            data=bad_currency_payload,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=sign_stripe_payload(bad_currency_payload),
        )
        self.assertEqual(r2.status_code, 400)

        order.refresh_from_db()
        self.product_size.refresh_from_db()
        self.assertEqual(order.status, "pending")
        self.assertEqual(self.product_size.stock, 5)
