import logging
from django.db.models import F
from django.db.models.signals import pre_save
from django.dispatch import receiver
from main.models import ProductSize
from .models import Order

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=Order)
def restore_stock_on_cancel(sender, instance, **kwargs):
    if not instance.pk:
        return

    try:
        old_order = Order.objects.get(pk=instance.pk)
    except Order.DoesNotExist:
        return

    if instance.status == "cancelled" and old_order.status != "cancelled":
        if old_order.status in ["processing", "shipped", "delivered"]:
            logger.info("Restoring stock for Order #%s...", instance.id)

            for item in instance.items.select_related("product", "size__size"):
                ProductSize.objects.select_for_update().filter(id=item.size_id).update(
                    stock=F("stock") + item.quantity
                )
                logger.info(
                    "Returned %s of %s (%s) to stock.",
                    item.quantity,
                    item.product.name,
                    item.size.size.name,
                )
