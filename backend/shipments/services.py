from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from .models import Milestone, Notification


def check_overdue():
    """Flag the step a shipment is stuck on and notify the customer and every admin (once per step).

    Only the earliest unfinished step is reported. Later steps are not 'overdue' in any useful
    sense until that one is done, and flagging all of them would flood people with alerts.
    """
    admins = list(get_user_model().objects.filter(role="admin"))
    now = timezone.now()
    count = 0
    candidates = (
        Milestone.objects.filter(actual_at__isnull=True, overdue_notified=False)
        .filter(
            Q(revised_expected_at__lt=now)
            | Q(revised_expected_at__isnull=True, expected_at__lt=now)
        )
        .exclude(shipment__status="delivered")
        .select_related("shipment__customer")
    )
    for m in candidates:
        if m.effective_expected >= now:
            continue
        first = (
            Milestone.objects.filter(shipment=m.shipment, actual_at__isnull=True)
            .order_by("sequence")
            .first()
        )
        if first.pk != m.pk:
            continue
        s = m.shipment
        msg = f"{s.shipment_id}: '{m.display_title}' is overdue (expected {m.effective_expected:%d %b, %H:%M})"
        recipients = {s.customer, *admins}
        Notification.objects.bulk_create(
            [
                Notification(
                    user=u, shipment=s, message=msg[:255], kind="milestone_overdue"
                )
                for u in recipients
            ]
        )
        m.overdue_notified = True
        m.save(update_fields=["overdue_notified"])
        count += 1
    return count
