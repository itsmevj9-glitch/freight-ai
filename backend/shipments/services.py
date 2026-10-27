from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import Milestone, Notification


def check_overdue():
    """Flag overdue milestones and notify the customer and all admins (once per milestone)."""
    admins = list(get_user_model().objects.filter(role="admin"))
    overdue = (
        Milestone.objects.filter(
            actual_at__isnull=True,
            expected_at__lt=timezone.now(),
            overdue_notified=False,
        )
        .exclude(shipment__status="delivered")
        .select_related("shipment__customer")
    )
    count = 0
    for m in overdue:
        s = m.shipment
        msg = f"{s.shipment_id}: '{m.get_name_display()}' is overdue (expected {m.expected_at:%d %b, %H:%M})"
        recipients = {s.customer, *admins}
        Notification.objects.bulk_create(
            [Notification(user=u, shipment=s, message=msg) for u in recipients]
        )
        m.overdue_notified = True
        m.save(update_fields=["overdue_notified"])
        count += 1
    return count
