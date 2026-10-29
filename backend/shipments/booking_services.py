"""Business rules for booking requests. Views and serializers stay thin and call these."""

import logging
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import (
    REJECTION_CATEGORIES,
    BookingEvent,
    BookingRequest,
    Notification,
    RouteOption,
    Shipment,
)

log = logging.getLogger(__name__)
DISPATCH_HOUR = 8  # default dispatch time of day for a requested date


def dispatch_datetime(day):
    return timezone.make_aware(datetime.combine(day, time(DISPATCH_HOUR)))


# ------------------------------------------------------------ capacity / rules
def week_bounds(day):
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def booked_tonnes(route, day, exclude_pk=None):
    start, end = week_bounds(day)
    qs = BookingRequest.objects.filter(
        route=route,
        status__in=["pending", "approved"],
        preferred_dispatch_date__range=(start, end),
    )
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return float(qs.aggregate(t=Sum("total_weight_kg"))["t"] or 0) / 1000


def capacity_info(route, day, tonnes, exclude_pk=None):
    """Indicative capacity for the dispatch week (pending + approved requests count)."""
    booked = booked_tonnes(route, day, exclude_pk)
    remaining = max(route.weekly_capacity_tonnes - booked, 0)
    if remaining < tonnes:
        status = "full"
    elif remaining - tonnes < 0.2 * route.weekly_capacity_tonnes:
        status = "limited"
    else:
        status = "available"
    return {
        "status": status,
        "remaining_tonnes": round(remaining, 1),
        "weekly_capacity_tonnes": route.weekly_capacity_tonnes,
        "week_start": week_bounds(day)[0].isoformat(),
    }


def active_disruptions(route, day):
    return [d for d in route.disruptions.all() if d.covers(day)]


def check_route(route, category, tonnes, day, exclude_pk=None):
    """Return (reasons it cannot take this cargo, capacity dict)."""
    reasons = []
    allowed = {c.pk for c in route.allowed_categories.all()}
    if allowed and category.pk not in allowed:
        reasons.append(f"This service does not carry {category.name.lower()}")
    if tonnes > route.max_weight_tonnes:
        reasons.append(
            f"Maximum {route.max_weight_tonnes} tonnes per booking on this service"
        )
    for d in active_disruptions(route, day):
        reasons.append(f"{d.title} ({d.start_date:%d %b} to {d.end_date:%d %b})")
    cap = capacity_info(route, day, tonnes, exclude_pk)
    if cap["status"] == "full":
        reasons.append(
            f"Not enough indicative capacity that week (about {cap['remaining_tonnes']} t left)"
        )
    return reasons, cap


def build_option(route, category, tonnes, day):
    reasons, cap = check_route(route, category, tonnes, day)
    dispatch_at = dispatch_datetime(day)
    scheduled = dispatch_at + timedelta(hours=route.transit_hours)
    return {
        "id": route.pk,
        "name": route.name,
        "service_type": route.service_type,
        "service_label": route.get_service_type_display(),
        "origin": route.origin,
        "destination": route.destination,
        "via": route.via_list,
        "distance_km": round(route.distance_km),
        "estimated_cost": float(route.quote(tonnes, category)),
        "transit_hours": route.transit_hours,
        "avg_delay_hours": round(route.avg_delay_hours, 1),
        "dispatch_at": dispatch_at.isoformat(),
        "scheduled_arrival": scheduled.isoformat(),
        "typical_arrival": (
            scheduled + timedelta(hours=route.avg_delay_hours)
        ).isoformat(),
        "capacity": cap,
        "restrictions": [
            r.strip() for r in route.restrictions.splitlines() if r.strip()
        ],
        "is_simulated": route.is_simulated,
        "suitable": not reasons,
        "unsuitable_reasons": reasons,
    }


def search_routes(origin, destination, category, tonnes, day):
    routes = RouteOption.objects.filter(
        is_active=True, origin__iexact=origin, destination__iexact=destination
    ).prefetch_related("allowed_categories", "disruptions")
    options = [build_option(r, category, tonnes, day) for r in routes]
    options.sort(key=lambda o: (not o["suitable"], o["estimated_cost"]))
    message = ""
    if not options:
        message = (
            f"No freight service is listed between {origin} and {destination}. "
            "Try a different origin or destination."
        )
    elif not any(o["suitable"] for o in options):
        message = (
            "Services exist on this corridor, but none can take this cargo as entered. "
            "The reasons are listed below. Change the dispatch date, weight or cargo and search again."
        )
    return {"options": options, "message": message}


# ------------------------------------------------------------ notifications
def notify(user, message, *, shipment=None, booking=None, kind="", dedupe_key=""):
    """Create a notification once. The same event processed twice does not notify twice."""
    if (
        dedupe_key
        and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists()
    ):
        return None
    return Notification.objects.create(
        user=user,
        message=message[:255],
        shipment=shipment,
        booking=booking,
        kind=kind,
        dedupe_key=dedupe_key,
    )


def notify_admins(message, **kw):
    key = kw.pop("dedupe_key", "")
    for admin in get_user_model().objects.filter(role="admin"):
        notify(admin, message, dedupe_key=key, **kw)


# ------------------------------------------------------------ lifecycle
def _log(booking, action, actor, category="", message=""):
    BookingEvent.objects.create(
        booking=booking, action=action, actor=actor, category=category, message=message
    )


@transaction.atomic
def submit_booking(booking, actor):
    booking.status = "pending"
    booking.submitted_at = timezone.now()
    booking.save(update_fields=["status", "submitted_at", "updated_at"])
    note = ""
    if actor.pk != booking.customer_id:
        note = f"Created by {actor.username} on behalf of {booking.customer.username}"
    _log(booking, "submitted", actor, message=note)
    notify(
        booking.customer,
        f"{booking.reference} submitted. It is waiting for administrator approval.",
        booking=booking,
        kind="booking_submitted",
        dedupe_key=f"booking-{booking.pk}-submitted",
    )
    notify_admins(
        f"New booking request {booking.reference} from {booking.customer.username}: "
        f"{booking.origin} to {booking.destination}.",
        booking=booking,
        kind="booking_new",
        dedupe_key=f"booking-{booking.pk}-new",
    )
    return booking


def _refresh_prediction(shipment_pk):
    try:
        from .ml.predictor import refresh_predictions

        s = Shipment.objects.prefetch_related("milestones", "predictions").get(
            pk=shipment_pk
        )
        refresh_predictions([s])
    except Exception:  # a missing model must never block an approval
        log.exception("Prediction refresh failed for shipment %s", shipment_pk)


def create_shipment_for_booking(
    booking, route, cost, dispatch_at, admin, approved_at=None
):
    """Turn an approved booking into a tracked shipment with its route-specific milestones."""
    from .tracking_services import (
        build_tracking,
    )  # imported here: tracking_services imports this module

    shipment = Shipment.objects.create(
        customer=booking.customer,
        booking=booking,
        route=route,
        origin=booking.origin,
        destination=booking.destination,
        cargo_type=booking.cargo_category.ml_cargo_type,
        weight_kg=booking.total_weight_kg,
        description=booking.cargo_description,
        planned_transit_hours=route.transit_hours,
        estimated_cost=cost,
        status="booked",
    )
    build_tracking(
        shipment,
        via=route.via_list,
        transfer=route.transfer_list,
        transit_hours=route.transit_hours,
        category_slug=booking.cargo_category.slug,
        special_handling=booking.special_handling or [],
        dispatch_at=dispatch_at,
        approved_at=approved_at,
        service_name=route.name,
        admin=admin,
        booking_ref=booking.reference,
    )
    return shipment


@transaction.atomic
def approve_booking(
    booking_id, admin, dispatch_at=None, confirmed_cost=None, message="", route=None
):
    booking = (
        BookingRequest.objects.select_for_update()
        .select_related("customer", "route", "cargo_category")
        .get(pk=booking_id)
    )
    if booking.status != "pending":
        raise ValidationError(
            {
                "detail": f"Only pending requests can be approved. This one is {booking.status}."
            }
        )
    tonnes = float(booking.total_weight_kg) / 1000
    change_note = ""
    if route is not None and route.pk != booking.route_id:
        if (route.origin.lower(), route.destination.lower()) != (
            booking.origin.lower(),
            booking.destination.lower(),
        ):
            raise ValidationError(
                {
                    "route": "The service must run between the same origin and destination."
                }
            )
        change_note = f"Service changed from {booking.route.name} to {route.name}."
        booking.route = route
        booking.quoted_cost = route.quote(tonnes, booking.cargo_category)
        booking.quoted_transit_hours = route.transit_hours
        booking.quoted_avg_delay_hours = route.avg_delay_hours
    route = booking.route
    reasons, _ = check_route(
        route,
        booking.cargo_category,
        tonnes,
        booking.preferred_dispatch_date,
        exclude_pk=booking.pk,
    )
    if reasons:
        raise ValidationError(
            {
                "detail": "Cannot approve: "
                + "; ".join(reasons)
                + ". Reject the request with an explanation instead."
            }
        )

    now = timezone.now()
    dispatch_at = dispatch_at or max(
        dispatch_datetime(booking.preferred_dispatch_date), now + timedelta(hours=2)
    )
    if dispatch_at < now:
        raise ValidationError({"dispatch_at": "Dispatch time cannot be in the past."})
    cost = (
        Decimal(confirmed_cost) if confirmed_cost is not None else booking.quoted_cost
    )
    if cost <= 0:
        raise ValidationError(
            {"confirmed_cost": "Confirmed cost must be greater than zero."}
        )

    shipment = create_shipment_for_booking(booking, route, cost, dispatch_at, admin)

    booking.status = "approved"
    booking.decided_at, booking.decided_by = now, admin
    booking.confirmed_cost = cost
    booking.decision_message = message.strip()
    booking.save()
    _log(
        booking,
        "approved",
        admin,
        message=" ".join(x for x in (change_note, message.strip()) if x),
    )
    text = (
        f"{booking.reference} approved. Shipment {shipment.shipment_id} is booked; "
        f"dispatch planned for {dispatch_at:%d %b %Y, %H:%M}."
    )
    notify(
        booking.customer,
        text,
        shipment=shipment,
        booking=booking,
        kind="booking_approved",
        dedupe_key=f"booking-{booking.pk}-approved",
    )
    transaction.on_commit(lambda: _refresh_prediction(shipment.pk))
    return booking.pk


@transaction.atomic
def reject_booking(booking_id, admin, category, message):
    valid = dict(REJECTION_CATEGORIES)
    message = (message or "").strip()
    if category not in valid:
        raise ValidationError({"category": "Choose a rejection reason from the list."})
    if len(message) < 10:
        raise ValidationError(
            {
                "message": "Write a clear explanation for the customer (at least 10 characters)."
            }
        )
    booking = (
        BookingRequest.objects.select_for_update()
        .select_related("customer")
        .get(pk=booking_id)
    )
    if booking.status != "pending":
        raise ValidationError(
            {
                "detail": f"Only pending requests can be rejected. This one is {booking.status}."
            }
        )
    booking.status = "rejected"
    booking.decided_at, booking.decided_by = timezone.now(), admin
    booking.decision_category, booking.decision_message = category, message
    booking.save()
    _log(booking, "rejected", admin, category=category, message=message)
    notify(
        booking.customer,
        f"{booking.reference} was not approved: {valid[category]}. {message}",
        booking=booking,
        kind="booking_rejected",
        dedupe_key=f"booking-{booking.pk}-rejected",
    )
    return booking.pk


@transaction.atomic
def cancel_booking(booking_id, user):
    booking = BookingRequest.objects.select_for_update().get(pk=booking_id)
    if booking.customer_id != user.pk:
        raise PermissionDenied("Only the customer who made this request can cancel it.")
    if booking.status not in ("draft", "pending"):
        raise ValidationError(
            {"detail": f"A {booking.status} request cannot be cancelled."}
        )
    booking.status = "cancelled"
    booking.save(update_fields=["status", "updated_at"])
    _log(booking, "cancelled", user)
    return booking.pk
