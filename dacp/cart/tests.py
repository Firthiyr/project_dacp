from decimal import Decimal
from django.test import TestCase
from main.models import Category, Product, ProductSize, Size
from .models import Cart, CartItem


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
