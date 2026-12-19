from decimal import Decimal
from unittest.mock import MagicMock, patch
from django.contrib import admin
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from cart.models import Cart, CartItem
from main.models import Category, Product, ProductSize, Size
from payment.views import create_stripe_checkout_session
from users.models import CustomUser
from .admin import OrderItemInline
from .models import Order, OrderItem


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


@override_settings(**TEST_SETTINGS)
class CheckoutSecurityTests(TestCase):
    def setUp(self):
        self.user = make_user("buyer@example.com")
        self.category = Category.objects.create(name="Hats", slug="hats")
        self.size = Size.objects.create(name="L")
        self.product = Product.objects.create(
            name="Test Hat",
            slug="test-hat",
            category=self.category,
            color="Black",
            price=Decimal("500.00"),
            description="desc",
            main_image="products/test.jpg",
        )
        self.product_size = ProductSize.objects.create(
            product=self.product,
            size=self.size,
            stock=3,
        )
        self.client.force_login(self.user)
        session = self.client.session
        session.save()
        self.cart = Cart.objects.create(session_key=session.session_key)
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            product_size=self.product_size,
            quantity=2,
        )

    def _checkout_data(self, payment_provider="stripe", email="buyer@example.com"):
        return {
            "first_name": "Test",
            "last_name": "User",
            "email": email,
            "payment_provider": payment_provider,
        }

    # --- H-02: stock check on checkout + line_items from order.items + cancel_url ---
    def test_checkout_blocks_when_stock_decreased_below_cart_quantity(self):
        self.product_size.stock = 1
        self.product_size.save(update_fields=["stock"])

        response = self.client.post(reverse("orders:checkout"), self._checkout_data())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not enough stock")
        self.assertEqual(Order.objects.count(), 0)

    @patch("payment.views.stripe.checkout.Session.create")
    def test_stripe_session_uses_order_items_and_valid_cancel_url(self, mock_create):
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/c/pay/cs_test_ok"
        mock_session.payment_intent = "pi_test_ok"
        mock_create.return_value = mock_session

        order = Order.objects.create(
            user=self.user,
            first_name="Test",
            last_name="User",
            email=self.user.email,
            total_price=Decimal("1000.00"),
            payment_provider="stripe",
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            size=self.product_size,
            quantity=2,
            price=Decimal("500.00"),
        )
        # Очищаем корзину, чтобы доказать, что line_items берутся из order.items
        self.cart.clear()

        request = RequestFactory().get("/")
        create_stripe_checkout_session(order, request)

        kwargs = mock_create.call_args.kwargs
        self.assertEqual(
            kwargs["cancel_url"],
            f"http://127.0.0.1:8000/payment/stripe/cancel/?order_id={order.id}",
        )
        self.assertEqual(len(kwargs["line_items"]), 1)
        self.assertEqual(kwargs["line_items"][0]["quantity"], 2)
        self.assertEqual(kwargs["line_items"][0]["price_data"]["unit_amount"], 50000)

    # --- H-04: invalid provider & hiding raw exception text ---
    def test_checkout_rejects_heleket_provider_without_500(self):
        response = self.client.post(
            reverse("orders:checkout"), self._checkout_data(payment_provider="heleket")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Stripe")
        self.assertEqual(Order.objects.count(), 0)

    @patch("orders.views.create_stripe_checkout_session")
    def test_checkout_hides_internal_exception_and_deletes_order(self, mock_create):
        mock_create.side_effect = RuntimeError("super_secret_internal_token_leak")

        response = self.client.post(reverse("orders:checkout"), self._checkout_data())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "super_secret_internal_token_leak")
        self.assertContains(response, "Payment processing error")
        self.assertEqual(Order.objects.count(), 0)

    # --- M-02: server-side email protection ---
    @patch("orders.views.create_stripe_checkout_session")
    def test_checkout_ignores_spoofed_email_from_post(self, mock_create):
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/c/pay/cs_test_email"
        mock_create.return_value = mock_session

        response = self.client.post(
            reverse("orders:checkout"),
            self._checkout_data(email="evil@spoof.example"),
        )
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.email, self.user.email)

    # --- H-03: admin image_preview escapes HTML ---
    def test_admin_image_preview_escapes_html(self):
        evil_product = Product.objects.create(
            name="Evil Img Product",
            slug="evil-img-product",
            category=self.category,
            color="Black",
            price=Decimal("100.00"),
            main_image='products/a"><script>alert(1)</script>.jpg',
        )
        order = Order.objects.create(
            user=self.user,
            first_name="Test",
            last_name="User",
            email=self.user.email,
            total_price=Decimal("100.00"),
            payment_provider="stripe",
        )
        item = OrderItem.objects.create(
            order=order,
            product=evil_product,
            size=self.product_size,
            quantity=1,
            price=Decimal("100.00"),
        )
        inline = OrderItemInline(Order, admin.site)
        html = str(inline.image_preview(item))
        self.assertNotIn("<script>", html)
        self.assertNotIn('"max-width', html)
