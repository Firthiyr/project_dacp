from django import template
from cart.models import Cart

register = template.Library()


@register.simple_tag(takes_context=True)
def get_cart_count(context):
    request = context["request"]
    cart = getattr(request, "cart", None)
    if cart is not None:
        return cart.total_items

    session_key = request.session.session_key
    if not session_key:
        return 0

    try:
        return Cart.objects.get(session_key=session_key).total_items
    except Cart.DoesNotExist:
        return 0


@register.filter
def multiply(value, arg):
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0
