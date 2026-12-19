from decimal import Decimal
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from cart.models import Cart, CartItem
from main.models import Category, Product, ProductSize, Size
from orders.models import Order, OrderItem
from .forms import CustomUserLoginForm
from .models import CustomUser


TEST_SETTINGS = dict(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)


@override_settings(**TEST_SETTINGS)
class UsersModelAndFormsTests(TestCase):
    def test_create_user_returns_user_instance(self):
        user = CustomUser.objects.create_user(
            email="regular@example.com",
            first_name="Ivan",
            last_name="Petrenko",
            password="StrongPassword123!",
        )
        self.assertIsInstance(user, CustomUser)
        self.assertEqual(user.email, "regular@example.com")
        self.assertTrue(user.check_password("StrongPassword123!"))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser_returns_superuser(self):
        admin = CustomUser.objects.create_superuser(
            email="admin@example.com",
            first_name="Admin",
            last_name="User",
            password="StrongPassword123!",
        )
        self.assertIsInstance(admin, CustomUser)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password("StrongPassword123!"))

    def test_login_form_clean_returns_cleaned_data_dict(self):
        user = CustomUser.objects.create_user(
            email="login@example.com",
            first_name="Test",
            last_name="Login",
            password="StrongPassword123!",
        )
        request = RequestFactory().post("/users/login/")
        form = CustomUserLoginForm(
            request=request,
            data={"username": "login@example.com", "password": "StrongPassword123!"},
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsInstance(form.cleaned_data, dict)
        self.assertEqual(form.cleaned_data.get("username"), "login@example.com")
        self.assertEqual(form.get_user(), user)

    def test_logout_rejects_get_and_accepts_post(self):
        user = CustomUser.objects.create_user(
            email="logout@example.com",
            first_name="Test",
            last_name="Logout",
            password="StrongPassword123!",
        )
        self.client.force_login(user)

        get_resp = self.client.get(reverse("users:logout"))
        self.assertEqual(get_resp.status_code, 405)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)

        post_resp = self.client.post(reverse("users:logout"))
        self.assertEqual(post_resp.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_guest_cart_is_preserved_after_login(self):
        user = CustomUser.objects.create_user(
            email="merge@example.com",
            first_name="Test",
            last_name="Merge",
            password="StrongPassword123!",
        )
        category = Category.objects.create(name="Outerwear", slug="outerwear")
        size = Size.objects.create(name="XL")
        product = Product.objects.create(
            name="Merge Coat",
            category=category,
            color="Black",
            price=Decimal("2000.00"),
            main_image="products/coat.jpg",
        )
        ps = ProductSize.objects.create(product=product, size=size, stock=5)

        add_resp = self.client.post(
            reverse("cart:add_to_cart", args=[product.slug]),
            {"size_id": ps.id, "quantity": 2},
        )
        self.assertEqual(add_resp.status_code, 200)
        old_key = self.client.session.session_key
        self.assertEqual(Cart.objects.count(), 1)

        login_resp = self.client.post(
            reverse("users:login"),
            {"username": "merge@example.com", "password": "StrongPassword123!"},
        )
        self.assertEqual(login_resp.status_code, 302)
        new_key = self.client.session.session_key
        self.assertNotEqual(old_key, new_key)
        self.assertEqual(Cart.objects.count(), 1)
        merged_cart = Cart.objects.get(session_key=new_key)
        self.assertEqual(merged_cart.total_items, 2)
        self.assertEqual(CartItem.objects.filter(cart=merged_cart).count(), 1)

    def test_profile_shows_latest_order(self):
        user = CustomUser.objects.create_user(
            email="profile@example.com",
            first_name="Profile",
            last_name="Owner",
            password="StrongPassword123!",
        )
        self.client.force_login(user)

        empty_resp = self.client.get(reverse("users:profile"))
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, "Ви ще не робили замовлень")

        order = Order.objects.create(
            user=user,
            first_name="Profile",
            last_name="Owner",
            email=user.email,
            total_price=Decimal("2500.00"),
            status="processing",
            payment_provider="stripe",
        )

        resp = self.client.get(reverse("users:profile"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f"Замовлення #{order.id}")
        self.assertContains(resp, "Processing")
        self.assertContains(resp, "2500,00 грн")

    def test_order_detail_displays_size_and_totals(self):
        user = CustomUser.objects.create_user(
            email="detail@example.com",
            first_name="Detail",
            last_name="Owner",
            password="StrongPassword123!",
        )
        category = Category.objects.create(name="Coats", slug="coats")
        size = Size.objects.create(name="L")
        product = Product.objects.create(
            name="Detail Coat",
            category=category,
            color="Black",
            price=Decimal("1250.00"),
            main_image="products/dc.jpg",
        )
        ps = ProductSize.objects.create(product=product, size=size, stock=5)
        order = Order.objects.create(
            user=user,
            first_name="Detail",
            last_name="Owner",
            email=user.email,
            total_price=Decimal("2500.00"),
            status="processing",
            payment_provider="stripe",
        )
        OrderItem.objects.create(
            order=order,
            product=product,
            size=ps,
            quantity=2,
            price=Decimal("1250.00"),
        )

        self.client.force_login(user)
        resp = self.client.get(reverse("users:order_detail", args=[order.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Розмір: L | К-сть: 2")
        self.assertContains(resp, "Stripe")
        self.assertContains(resp, "2500,00 грн")

    def test_login_page_hides_forgot_password_stub(self):
        resp = self.client.get(reverse("users:login"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "Forgot your password")
        self.assertNotContains(resp, "Poseify")
