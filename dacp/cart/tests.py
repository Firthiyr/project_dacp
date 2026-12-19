from decimal import Decimal
from django.test import TestCase, override_settings
from django.urls import reverse
from main.models import Category, Product, ProductSize, Size
from .models import Cart, CartItem


TEST_SETTINGS = dict(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)


@override_settings(**TEST_SETTINGS)
class CartModelsTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Hats", slug="hats")
        self.size = Size.objects.create(name="OneSize")
        self.product = Product.objects.create(
            name="Wool Beanie",
            category=self.category,
            color="Black",
            price=Decimal("350.00"),
            main_image="products/beanie.jpg",
        )
        self.product_size = ProductSize.objects.create(
            product=self.product, size=self.size, stock=10
        )
        self.cart = Cart.objects.create(session_key="test-session-key-123456")

    def test_cart_item_str_uses_product_size(self):
        item = CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            product_size=self.product_size,
            quantity=2,
        )
        self.assertEqual(str(item), "Wool Beanie - OneSize x 2")

    def test_cart_subtotal_returns_decimal_zero_when_empty_and_sum_with_items(self):
        self.assertEqual(self.cart.subtotal, Decimal("0.00"))
        self.assertIsInstance(self.cart.subtotal, Decimal)

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            product_size=self.product_size,
            quantity=3,
        )
        self.assertEqual(self.cart.subtotal, Decimal("1050.00"))

    def test_anonymous_browse_does_not_create_session_or_cart(self):
        Cart.objects.all().delete()
        for url in [
            reverse("main:index"),
            reverse("main:catalog_all"),
            reverse("cart:cart_modal"),
            reverse("cart:cart_count"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn("sessionid", resp.cookies)
        self.assertEqual(Cart.objects.count(), 0)

        add_resp = self.client.post(
            reverse("cart:add_to_cart", args=[self.product.slug]),
            {"size_id": self.product_size.id, "quantity": 1},
        )
        self.assertEqual(add_resp.status_code, 200)
        self.assertEqual(Cart.objects.count(), 1)
        self.assertEqual(CartItem.objects.count(), 1)

    def test_cart_oob_uses_cart_badge_mobile_id(self):
        modal_resp = self.client.get(reverse("cart:cart_modal"))
        self.assertEqual(modal_resp.status_code, 200)
        self.assertContains(modal_resp, 'id="cart-badge-mobile"')
        self.assertNotContains(modal_resp, "mobile-nav-badge")

        clear_resp = self.client.post(
            reverse("cart:clear_cart"),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(clear_resp.status_code, 200)
        self.assertContains(clear_resp, 'id="cart-badge-mobile"')
        self.assertNotContains(clear_resp, "mobile-nav-badge")
