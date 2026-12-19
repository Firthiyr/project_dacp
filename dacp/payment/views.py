import logging
import stripe
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.response import TemplateResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from cart.views import CartMixin
from main.models import ProductSize
from orders.models import Order
from .models import ProcessedStripeEvent

logger = logging.getLogger(__name__)


def _get_base_url(request):
    site_url = getattr(settings, "SITE_URL", "").strip().rstrip("/")
    if site_url:
        return site_url
    return request.build_absolute_uri("/").rstrip("/")


def create_stripe_checkout_session(order, request):
    stripe.api_key = settings.STRIPE_SECRET_KEY
    if not stripe.api_key:
        raise ValueError("Stripe secret key is not configured.")

    line_items = []
    order_items = order.items.select_related("product", "size__size")
    for item in order_items:
        line_items.append(
            {
                "price_data": {
                    "currency": "uah",
                    "product_data": {
                        "name": f"{item.product.name} - {item.size.size.name}",
                    },
                    "unit_amount": int(item.price * 100),
                },
                "quantity": item.quantity,
            }
        )

    if not line_items:
        raise ValueError("Order has no items.")

    base_url = _get_base_url(request)
    checkout_session = stripe.checkout.Session.create(
        payment_method_types=["card"],
        line_items=line_items,
        mode="payment",
        success_url=f"{base_url}/payment/stripe/success/?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{base_url}/payment/stripe/cancel/?order_id={order.id}",
        metadata={"order_id": str(order.id)},
    )
    order.stripe_payment_intent_id = checkout_session.payment_intent or None
    order.payment_provider = "stripe"
    order.save(update_fields=["stripe_payment_intent_id", "payment_provider", "updated_at"])
    return checkout_session


@csrf_exempt
@require_POST
def stripe_webhook(request):
    endpoint_secret = settings.STRIPE_WEBHOOK_SECRET
    if not endpoint_secret:
        logger.error("STRIPE_WEBHOOK_SECRET is not configured.")
        return HttpResponse(status=500)

    payload = request.body
    sig_header = request.META.get("HTTP_STRIPE_SIGNATURE")
    if not sig_header:
        return HttpResponse(status=400)

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, endpoint_secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        logger.warning("Invalid Stripe webhook payload or signature.")
        return HttpResponse(status=400)

    # В stripe-python v17 Event не является dict и не имеет .get(); конвертируем в plain dict
    event_data = event.to_dict() if hasattr(event, "to_dict") else dict(event)
    event_type = event_data.get("type")
    if event_type == "checkout.session.completed":
        event_id = event_data.get("id")
        session = (event_data.get("data") or {}).get("object") or {}
        metadata = session.get("metadata") or {}
        order_id = metadata.get("order_id")

        if not event_id or not order_id:
            logger.warning("Stripe webhook missing event_id or order_id.")
            return HttpResponse(status=400)

        if session.get("payment_status") != "paid":
            logger.info(
                "Ignoring unpaid checkout session for event=%s order_id=%s payment_status=%s",
                event_id,
                order_id,
                session.get("payment_status"),
            )
            return HttpResponse(status=200)

        with transaction.atomic():
            if ProcessedStripeEvent.objects.filter(event_id=event_id).exists():
                return HttpResponse(status=200)

            try:
                order = Order.objects.select_for_update().get(id=order_id)
            except (Order.DoesNotExist, ValueError, TypeError):
                logger.warning("Order not found for Stripe webhook: order_id=%s", order_id)
                return HttpResponse(status=400)

            if order.status != "pending":
                ProcessedStripeEvent.objects.get_or_create(
                    event_id=event_id,
                    defaults={"event_type": event_type, "order": order},
                )
                return HttpResponse(status=200)

            expected_currency = "uah"
            expected_amount = int(order.total_price * 100)
            actual_currency = (session.get("currency") or "").lower()
            actual_amount = session.get("amount_total")
            if actual_currency != expected_currency or actual_amount != expected_amount:
                logger.error(
                    "Stripe amount/currency mismatch for order=%s: expected %s %s, got %s %s",
                    order.id,
                    expected_amount,
                    expected_currency,
                    actual_amount,
                    actual_currency,
                )
                return HttpResponse(status=400)

            payment_intent = session.get("payment_intent") or None
            if (
                payment_intent
                and Order.objects.filter(stripe_payment_intent_id=payment_intent)
                .exclude(id=order.id)
                .exists()
            ):
                logger.error(
                    "Stripe payment_intent %s already assigned to another order (received for order=%s)",
                    payment_intent,
                    order.id,
                )
                return HttpResponse(status=400)

            order_items = list(order.items.select_related("product", "size__size"))
            size_ids = sorted({item.size_id for item in order_items})
            locked_sizes = {
                ps.id: ps
                for ps in ProductSize.objects.select_for_update()
                .filter(id__in=size_ids)
                .order_by("id")
            }

            for item in order_items:
                product_size = locked_sizes.get(item.size_id)
                if not product_size:
                    logger.warning(
                        "ProductSize %s missing while processing order %s",
                        item.size_id,
                        order.id,
                    )
                    continue
                if product_size.stock >= item.quantity:
                    product_size.stock -= item.quantity
                else:
                    logger.warning(
                        "Insufficient stock for order %s: item=%s requested=%s available=%s",
                        order.id,
                        product_size,
                        item.quantity,
                        product_size.stock,
                    )
                    product_size.stock = 0
                product_size.save(update_fields=["stock"])

            order.status = "processing"
            if payment_intent:
                order.stripe_payment_intent_id = payment_intent
            order.save(update_fields=["status", "stripe_payment_intent_id", "updated_at"])

            ProcessedStripeEvent.objects.create(
                event_id=event_id,
                event_type=event_type,
                order=order,
            )

    return HttpResponse(status=200)


@login_required(login_url="/users/login/")
def stripe_success(request):
    session_id = request.GET.get("session_id")
    if not session_id:
        return redirect("main:index")

    stripe.api_key = settings.STRIPE_SECRET_KEY
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.error.StripeError:
        logger.exception("Failed to retrieve Stripe checkout session %s", session_id)
        return redirect("main:index")

    if getattr(session, "payment_status", None) != "paid":
        return redirect("orders:checkout")

    metadata = getattr(session, "metadata", None)
    if metadata is not None and hasattr(metadata, "to_dict"):
        metadata = metadata.to_dict()
    order_id = metadata.get("order_id") if isinstance(metadata, dict) else None
    if not order_id:
        return redirect("main:index")

    order = get_object_or_404(Order, id=order_id, user=request.user)

    cart = CartMixin().get_cart(request, create=False)
    if cart is not None:
        cart.clear()

    context = {"order": order}
    if request.headers.get("HX-Request"):
        return TemplateResponse(
            request, "payment/stripe_success_content.html", context
        )
    return render(request, "payment/stripe_success.html", context)


@login_required(login_url="/users/login/")
def stripe_cancel(request):
    order_id = request.GET.get("order_id")
    if not order_id:
        return redirect("orders:checkout")

    order = get_object_or_404(Order, id=order_id, user=request.user)
    if order.status != "pending":
        return redirect("users:profile")

    # Не изменяем статус заказа на GET-запросе (защита от CSRF и state-changing GET)
    context = {"order": order}
    if request.headers.get("HX-Request"):
        return TemplateResponse(
            request, "payment/stripe_cancel_content.html", context
        )
    return render(request, "payment/stripe_cancel.html", context)
