from django.db import transaction
from main.models import ProductSize
from .models import Cart, CartItem


def merge_session_cart(old_session_key, new_session_key):
    if not old_session_key or not new_session_key or old_session_key == new_session_key:
        return

    with transaction.atomic():
        old_cart = Cart.objects.select_for_update().filter(session_key=old_session_key).first()
        if old_cart is None:
            return

        old_items = list(old_cart.items.select_related("product_size"))
        if not old_items:
            old_cart.delete()
            return

        target_cart, _ = Cart.objects.get_or_create(session_key=new_session_key)
        for old_item in old_items:
            product_size = ProductSize.objects.select_for_update().filter(
                id=old_item.product_size_id
            ).first()
            if not product_size or product_size.stock <= 0:
                continue

            existing = target_cart.items.select_for_update().filter(
                product_id=old_item.product_id,
                product_size_id=old_item.product_size_id,
            ).first()
            if existing:
                existing.quantity = min(existing.quantity + old_item.quantity, product_size.stock)
                existing.save(update_fields=["quantity"])
            else:
                CartItem.objects.create(
                    cart=target_cart,
                    product_id=old_item.product_id,
                    product_size_id=old_item.product_size_id,
                    quantity=min(old_item.quantity, product_size.stock),
                )

        old_cart.delete()
