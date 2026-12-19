import logging
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.template.response import TemplateResponse
from django.utils.decorators import method_decorator
from django.views.generic import View
from cart.views import CartMixin
from main.models import ProductSize
from payment.views import create_stripe_checkout_session
from .forms import OrderForm
from .models import Order, OrderItem

logger = logging.getLogger(__name__)


@method_decorator(login_required(login_url="/users/login/"), name="dispatch")
class CheckoutView(CartMixin, View):
    def _build_context(self, form, cart, total_price, error_message=None):
        context = {
            "form": form,
            "cart": cart,
            "cart_items": cart.items.select_related(
                "product", "product_size__size"
            ).order_by("-added_at"),
            "total_price": total_price,
        }
        if error_message:
            context["error_message"] = error_message
        return context

    def _render_checkout(self, request, context):
        if request.headers.get("HX-Request"):
            return TemplateResponse(request, "orders/checkout_content.html", context)
        return render(request, "orders/checkout.html", context)

    def get(self, request):
        cart = self.get_cart(request)
        logger.debug(
            "Checkout view: session_key=%s, cart_id=%s, total_items=%s, subtotal=%s",
            request.session.session_key,
            cart.id,
            cart.total_items,
            cart.subtotal,
        )

        if cart.total_items == 0:
            logger.warning("Cart is empty, redirecting to cart page")
            if request.headers.get("HX-Request"):
                return TemplateResponse(
                    request, "orders/empty_cart.html", {"message": "Your cart is empty"}
                )
            return redirect("cart:cart_modal")

        form = OrderForm(user=request.user)
        context = self._build_context(form, cart, cart.subtotal)
        return self._render_checkout(request, context)

    def post(self, request):
        cart = self.get_cart(request)
        payment_provider = request.POST.get("payment_provider")
        logger.debug(
            "Checkout POST: session_key=%s, cart_id=%s, total_items=%s, payment_provider=%s",
            request.session.session_key,
            cart.id,
            cart.total_items,
            payment_provider,
        )

        if cart.total_items == 0:
            logger.warning("Cart is empty, redirecting to cart page")
            if request.headers.get("HX-Request"):
                return TemplateResponse(
                    request, "orders/empty_cart.html", {"message": "Your cart is empty"}
                )
            return redirect("cart:cart_modal")

        if payment_provider != "stripe":
            logger.warning("Invalid or missing payment provider: %s", payment_provider)
            context = self._build_context(
                OrderForm(user=request.user),
                cart,
                cart.subtotal,
                error_message="Please select a valid payment provider (Stripe).",
            )
            return self._render_checkout(request, context)

        form_data = request.POST.copy()
        form_data["email"] = request.user.email
        form = OrderForm(form_data, user=request.user)

        if not form.is_valid():
            logger.warning("Form validation error: %s", form.errors)
            context = self._build_context(
                form,
                cart,
                cart.subtotal,
                error_message="Please correct the errors on the form.",
            )
            return self._render_checkout(request, context)

        order = None
        try:
            with transaction.atomic():
                cart_items = list(
                    cart.items.select_related("product", "product_size__size").order_by(
                        "product_size_id"
                    )
                )
                if not cart_items:
                    if request.headers.get("HX-Request"):
                        return TemplateResponse(
                            request,
                            "orders/empty_cart.html",
                            {"message": "Your cart is empty"},
                        )
                    return redirect("cart:cart_modal")

                size_ids = sorted({item.product_size_id for item in cart_items})
                locked_sizes = {
                    ps.id: ps
                    for ps in ProductSize.objects.select_for_update()
                    .filter(id__in=size_ids)
                    .order_by("id")
                }

                for item in cart_items:
                    ps = locked_sizes.get(item.product_size_id)
                    if not ps or item.quantity > ps.stock:
                        available = ps.stock if ps else 0
                        context = self._build_context(
                            form,
                            cart,
                            cart.subtotal,
                            error_message=(
                                f"Not enough stock for {item.product.name} "
                                f"({item.product_size.size.name}). Available: {available}."
                            ),
                        )
                        return self._render_checkout(request, context)

                total_price = sum(
                    (
                        Decimal(str(item.product.price)) * item.quantity
                        for item in cart_items
                    ),
                    Decimal("0.00"),
                )

                order = Order.objects.create(
                    user=request.user,
                    first_name=form.cleaned_data["first_name"],
                    last_name=form.cleaned_data["last_name"],
                    email=request.user.email,
                    company=form.cleaned_data["company"],
                    address1=form.cleaned_data["address1"],
                    address2=form.cleaned_data["address2"],
                    city=form.cleaned_data["city"],
                    country=form.cleaned_data["country"],
                    province=form.cleaned_data["province"],
                    postal_code=form.cleaned_data["postal_code"],
                    phone=form.cleaned_data["phone"],
                    special_instructions="",
                    total_price=total_price,
                    payment_provider="stripe",
                )

                for item in cart_items:
                    OrderItem.objects.create(
                        order=order,
                        product=item.product,
                        size=item.product_size,
                        quantity=item.quantity,
                        price=item.product.price or Decimal("0.00"),
                    )

                logger.info("Creating Stripe checkout session for order=%s", order.id)
                checkout_session = create_stripe_checkout_session(order, request)

            if request.headers.get("HX-Request"):
                response = HttpResponse(status=200)
                response["HX-Redirect"] = checkout_session.url
                return response
            return redirect(checkout_session.url)
        except Exception:
            logger.exception("Error creating Stripe payment session")
            if order and order.pk:
                order.delete()
            context = self._build_context(
                form,
                cart,
                cart.subtotal,
                error_message="Payment processing error. Please try again later.",
            )
            return self._render_checkout(request, context)
