import re
from django.db import models
from django.utils.text import slugify

HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
COLOR_HEX_MAP = {
    # Українська
    "чорний": "#111111",
    "білий": "#FFFFFF",
    "сірий": "#6B7280",
    "синій": "#1D4ED8",
    "блакитний": "#38BDF8",
    "темно-синій": "#1E3A8A",
    "коричневий": "#78350F",
    "гірчичний": "#D4A017",
    "бежевий": "#D6C5B3",
    "зелений": "#15803D",
    "оливковий": "#556B2F",
    "червоний": "#B91C1C",
    "бордовий": "#7F1D1D",
    "жовтий": "#EAB308",
    "помаранчевий": "#EA580C",
    "рожевий": "#EC4899",
    "фіолетовий": "#7E22CE",
    "хакі": "#6B705C",
    # Російська
    "черный": "#111111",
    "чёрный": "#111111",
    "белый": "#FFFFFF",
    "серый": "#6B7280",
    "синий": "#1D4ED8",
    "голубой": "#38BDF8",
    "коричневый": "#78350F",
    "горчичный": "#D4A017",
    "бежевый": "#D6C5B3",
    "зеленый": "#15803D",
    "зелёный": "#15803D",
    "оливковый": "#556B2F",
    "красный": "#B91C1C",
    "бордовый": "#7F1D1D",
    "желтый": "#EAB308",
    "жёлтый": "#EAB308",
    "оранжевый": "#EA580C",
    "розовый": "#EC4899",
    "фиолетовый": "#7E22CE",
    "хаки": "#6B705C",
    # Англійська
    "black": "#111111",
    "white": "#FFFFFF",
    "gray": "#6B7280",
    "grey": "#6B7280",
    "blue": "#1D4ED8",
    "navy": "#1E3A8A",
    "brown": "#78350F",
    "mustard": "#D4A017",
    "beige": "#D6C5B3",
    "green": "#15803D",
    "olive": "#556B2F",
    "red": "#B91C1C",
    "burgundy": "#7F1D1D",
    "yellow": "#EAB308",
    "orange": "#EA580C",
    "pink": "#EC4899",
    "purple": "#7E22CE",
    "khaki": "#6B705C",
}

# Create your models here.


class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True)

    @property
    def color_hex(self) -> str:
        raw = (self.color or "").strip().lower()
        if raw in COLOR_HEX_MAP:
            return COLOR_HEX_MAP[raw]
        if HEX_COLOR_RE.match(raw):
            return raw
        return "#9CA3AF"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Size(models.Model):
    name = models.CharField(max_length=25, unique=True)

    def __str__(self):
        return self.name


class ProductSize(models.Model):
    product = models.ForeignKey(
        "Product", on_delete=models.CASCADE, related_name="product_sizes"
    )
    size = models.ForeignKey(Size, on_delete=models.CASCADE)
    stock = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "size"],
                name="unique_product_size",
            )
        ]

    def __str__(self):
        return f"{self.size.name} - ({self.stock} in stock) for {self.product.name}"


class Product(models.Model):
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=100, unique=True)
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="products"
    )
    color = models.CharField(max_length=50)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    main_image = models.ImageField(upload_to="products/")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    @property
    def color_hex(self) -> str:
        raw = (self.color or "").strip().lower()
        if raw in COLOR_HEX_MAP:
            return COLOR_HEX_MAP[raw]
        if HEX_COLOR_RE.match(raw):
            return raw
        return "#9CA3AF"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to="products/extra/")

    def __str__(self):
        return f"Image for {self.product.name}"


class Banner(models.Model):
    title = models.CharField(max_length=200, verbose_name="Title")
    subtitle = models.CharField(
        max_length=200, blank=True, null=True, verbose_name="Subtitle"
    )
    image = models.ImageField(upload_to="sliders/", verbose_name="Image (1920x1080)")
    is_active = models.BooleanField(default=True, verbose_name="Active")
    order = models.IntegerField(default=0, verbose_name="Display order")

    button_text = models.CharField(
        max_length=50, default="Shop Now", verbose_name="Text for button"
    )
    button_link = models.CharField(
        max_length=200,
        default="main:catalog_all",
        verbose_name="Link (e.g., main:catalog_all)",
    )

    class Meta:
        verbose_name = "Banner on the main page"
        verbose_name_plural = "Banners on the main page"
        ordering = ["order"]

    def __str__(self):
        return self.title
