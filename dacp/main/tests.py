from decimal import Decimal
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import Category, Product, ProductSize, Size


TEST_SETTINGS = dict(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)


@override_settings(**TEST_SETTINGS)
class MainModelsAndCatalogTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Jackets", slug="jackets")
        self.size_m = Size.objects.create(name="M")
        self.size_l = Size.objects.create(name="L")

    def test_product_str_and_save_autogenerates_slug_and_persists_updates(self):
        product = Product(
            name="Storm Parka",
            category=self.category,
            color="Black",
            price=Decimal("1500.00"),
            description="Waterproof jacket",
            main_image="products/storm.jpg",
        )
        product.save()

        self.assertEqual(product.slug, "storm-parka")
        self.assertEqual(str(product), "Storm Parka")

        product.price = Decimal("1799.00")
        product.name = "Storm Parka Pro"
        product.save()
        product.refresh_from_db()

        self.assertEqual(product.price, Decimal("1799.00"))
        self.assertEqual(product.name, "Storm Parka Pro")
        self.assertEqual(product.slug, "storm-parka")

    def test_size_name_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Size.objects.create(name="M")

    def test_product_size_unique_per_product(self):
        product = Product.objects.create(
            name="Unique Size Jacket",
            category=self.category,
            color="Blue",
            price=Decimal("1200.00"),
            main_image="products/u.jpg",
        )
        ProductSize.objects.create(product=product, size=self.size_m, stock=3)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductSize.objects.create(product=product, size=self.size_m, stock=7)

    def test_catalog_size_filter_excludes_zero_stock_even_when_other_size_in_stock(self):
        product_a = Product.objects.create(
            name="Product Alpha",
            category=self.category,
            color="Black",
            price=Decimal("1000.00"),
            main_image="products/a.jpg",
        )
        product_b = Product.objects.create(
            name="Product Beta",
            category=self.category,
            color="Gray",
            price=Decimal("1100.00"),
            main_image="products/b.jpg",
        )
        ProductSize.objects.create(product=product_a, size=self.size_m, stock=0)
        ProductSize.objects.create(product=product_a, size=self.size_l, stock=5)
        ProductSize.objects.create(product=product_b, size=self.size_m, stock=2)

        response_m = self.client.get(reverse("main:catalog_all"), {"size": "M"})
        self.assertEqual(response_m.status_code, 200)
        self.assertNotContains(response_m, "Product Alpha")
        self.assertContains(response_m, "Product Beta")

        response_l = self.client.get(reverse("main:catalog_all"), {"size": "L"})
        self.assertEqual(response_l.status_code, 200)
        self.assertContains(response_l, "Product Alpha")
        self.assertNotContains(response_l, "Product Beta")

    def test_catalog_invalid_price_params_do_not_500(self):
        response = self.client.get(
            reverse("main:catalog_all"),
            {"min_price": "abc", "max_price": "NaN"},
        )
        self.assertEqual(response.status_code, 200)

    def test_vary_hx_request_header_present(self):
        resp_full = self.client.get(reverse("main:catalog_all"))
        self.assertEqual(resp_full.status_code, 200)
        self.assertIn("HX-Request", resp_full.headers.get("Vary", ""))

        resp_htmx = self.client.get(
            reverse("main:catalog_all"),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp_htmx.status_code, 200)
        self.assertIn("HX-Request", resp_htmx.headers.get("Vary", ""))

    def test_product_color_hex_mapping_and_fallback(self):
        p_brown = Product(color="коричневий")
        self.assertEqual(p_brown.color_hex, "#78350F")

        p_evil = Product(color="red; background: url(https://evil.example)")
        self.assertEqual(p_evil.color_hex, "#9CA3AF")

    def test_catalog_preserves_filters_and_all_resets_only_size(self):
        product = Product.objects.create(
            name="Filter Jacket",
            category=self.category,
            color="Black",
            price=Decimal("1500.00"),
            main_image="products/fj.jpg",
        )
        ProductSize.objects.create(product=product, size=self.size_m, stock=4)

        resp = self.client.get(
            reverse("main:catalog_all"),
            {
                "q": "Filter",
                "min_price": "1000",
                "max_price": "2000",
                "size": "M",
                "sort": "price_low",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Filter Jacket")
        self.assertContains(resp, 'value="price_low" selected')
        self.assertEqual(resp.context["preserved_query_no_size"].count("size="), 0)
        self.assertIn("q=Filter", resp.context["preserved_query_no_size"])
        self.assertIn("min_price=1000", resp.context["preserved_query_no_size"])
        self.assertIn("max_price=2000", resp.context["preserved_query_no_size"])
        self.assertIn("sort=price_low", resp.context["preserved_query_no_size"])
        self.assertNotContains(resp, 'hx-vals="{"')
        self.assertEqual(resp.content.decode().count('<select name="sort"'), 1)

    def test_product_detail_stock_status_and_empty_image(self):
        product = Product.objects.create(
            name="Zero Stock Jacket",
            category=self.category,
            color="Black",
            price=Decimal("900.00"),
            main_image="",
        )
        ProductSize.objects.create(product=product, size=self.size_m, stock=0)

        resp = self.client.get(reverse("main:product_detail", args=[product.slug]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-initial-stock="0"')
        self.assertContains(resp, 'data-stock="0"')
        self.assertContains(resp, "Немає в наявності")
        self.assertNotContains(resp, "Size Guide")
        self.assertNotContains(resp, "fa-heart")
        self.assertNotContains(resp, "fa-expand")
        self.assertNotContains(resp, "Poseify")

    def test_favicon_and_footer_year(self):
        fav = self.client.get("/favicon.ico")
        self.assertEqual(fav.status_code, 302)
        self.assertEqual(fav.headers["Location"], "/static/img/favicon.svg")

        home = self.client.get(reverse("main:index"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, f"&copy; {timezone.now().year} FLUX. Усі права захищено.")
        self.assertNotContains(home, "animate.min.css")
        self.assertNotContains(home, "js/main.js")
        self.assertNotContains(home, "fa-instagram")
        self.assertNotContains(home, "Poseify")
