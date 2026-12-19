from django.test import RequestFactory, TestCase, override_settings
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
