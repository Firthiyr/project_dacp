from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.views.generic import View
from main.models import Product, ProductSize
from .forms import AddToCartForm
from .models import Cart, CartItem


class CartMixin:
    def get_cart(self, request, create=False):
        cart = getattr(request, "cart", None)
        if cart is not None:
            return cart

        session_key = request.session.session_key
        if not session_key:
            if not create:
                return None
            request.session.create()
            session_key = request.session.session_key

        if create:
            cart, _ = Cart.objects.get_or_create(session_key=session_key)
            request.cart = cart
            request.session["cart_id"] = cart.id
            request.session.modified = True
            return cart

        cart = Cart.objects.filter(session_key=session_key).first()
        request.cart = cart
        return cart


def _get_cart_items(cart):
    if cart is None:
        return []
    return cart.items.select_related("product", "product_size__size").order_by("-added_at")


class CartModalView(CartMixin, View):
    def get(self, request):
        cart = self.get_cart(request, create=False)
        context = {
            "cart": cart,
            "cart_items": _get_cart_items(cart),
        }
        return TemplateResponse(request, "cart/cart_modal.html", context)


class AddToCartView(CartMixin, View):
    @transaction.atomic
    def post(self, request, slug):
        cart = self.get_cart(request, create=True)
        product = get_object_or_404(Product, slug=slug)
        form = AddToCartForm(request.POST, product=product)

        if not form.is_valid():
            return JsonResponse(
                {
                    "error": "Invalid form data",
                    "errors": form.errors,
                },
                status=400,
            )

        # Логіка вибору розміру з блокуванням рядка для захисту від гонок (TOCTOU)
        size_id = form.cleaned_data.get("size_id")
        if size_id:
            product_size = get_object_or_404(
                ProductSize.objects.select_for_update(),
                id=size_id,
                product=product,
            )
        else:
            product_size = (
                product.product_sizes.select_for_update()
                .filter(stock__gt=0)
                .order_by("id")
                .first()
            )
            if not product_size:
                return JsonResponse(
                    {"error": "No sizes available"},
                    status=400,
                )

        quantity = form.cleaned_data["quantity"]

        # Перевірка товару на складі
        if product_size.stock < quantity:
            return JsonResponse(
                {"error": f"Only {product_size.stock} items available"}, status=400
            )

        # Перевірка, чи є товар у корзині
        existing_item = cart.items.filter(
            product=product,
            product_size=product_size,
        ).first()

        if existing_item:
            if existing_item.quantity + quantity > product_size.stock:
                return JsonResponse(
                    {
                        "error": f"Can't add {quantity} items. Only {product_size.stock - existing_item.quantity} more available."
                    },
                    status=400,
                )
            existing_item.quantity += quantity
            existing_item.save()
            cart_item = existing_item
        else:
            cart_item = CartItem.objects.create(
                cart=cart, product=product, product_size=product_size, quantity=quantity
            )

        request.session["cart_id"] = cart.id
        request.session.modified = True

        return JsonResponse(
            {
                "success": True,
                "total_items": cart.total_items,
                "message": f"{product.name} added to cart",
                "cart_item_id": cart_item.id,
            }
        )


class UpdateCartItemView(CartMixin, View):
    @transaction.atomic
    def post(self, request, item_id):
        cart = self.get_cart(request, create=False)
        if cart is None:
            return JsonResponse({"error": "Cart not found"}, status=404)

        cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)

        try:
            quantity = int(request.POST.get("quantity", 1))
        except ValueError:
            return JsonResponse({"error": "Invalid quantity format"}, status=400)

        if quantity < 0:
            return JsonResponse({"error": "Invalid quantity"}, status=400)

        if quantity == 0:
            cart_item.delete()
        else:
            product_size = ProductSize.objects.select_for_update().get(
                id=cart_item.product_size_id
            )
            if quantity > product_size.stock:
                return JsonResponse(
                    {"error": f"Only {product_size.stock} items available"},
                    status=400,
                )
            cart_item.quantity = quantity
            cart_item.save()

        request.session["cart_id"] = cart.id
        request.session.modified = True

        context = {
            "cart": cart,
            "cart_items": _get_cart_items(cart),
        }
        return TemplateResponse(request, "cart/cart_modal.html", context)


class RemoveCartItemView(CartMixin, View):
    def post(self, request, item_id):
        cart = self.get_cart(request, create=False)
        if cart is None:
            return JsonResponse({"error": "Item not found"}, status=404)

        try:
            cart_item = cart.items.get(id=item_id)
            cart_item.delete()

            request.session["cart_id"] = cart.id
            request.session.modified = True
            context = {
                "cart": cart,
                "cart_items": _get_cart_items(cart),
            }
            return TemplateResponse(request, "cart/cart_modal.html", context)
        except CartItem.DoesNotExist:
            return JsonResponse({"error": "Item not found"}, status=400)


class CartCountView(CartMixin, View):
    def get(self, request):
        cart = self.get_cart(request, create=False)
        if cart is None:
            return JsonResponse({"total_items": 0, "subtotal": 0.0})
        return JsonResponse(
            {"total_items": cart.total_items, "subtotal": float(cart.subtotal)}
        )


class ClearCartView(CartMixin, View):
    def post(self, request):
        cart = self.get_cart(request, create=False)
        if cart is not None:
            cart.clear()
            request.session["cart_id"] = cart.id
            request.session.modified = True

        if request.headers.get("HX-Request"):
            return TemplateResponse(
                request,
                "cart/cart_empty.html",
                {"cart": cart},
            )
        return JsonResponse({"success": True, "message": "Cart cleared"})


class CartSummaryView(CartMixin, View):
    def get(self, request):
        cart = self.get_cart(request, create=False)
        context = {
            "cart": cart,
            "cart_items": _get_cart_items(cart),
        }
        return TemplateResponse(request, "cart/cart_summary.html", context)
