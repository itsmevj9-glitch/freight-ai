"""Shipment tracking rules. Views stay thin and call these functions."""
import logging
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .booking_services import notify
from .models import Milestone, OperationalException, Shipment, TrackingUpdate
from .timefmt import fmt_dt

log = logging.getLogger(__name__)

PHASE_ORDER = ['booked', 'dispatched', 'in_transit', 'delivered']
INSPECTION_SLUGS = {'chemicals', 'perishable', 'machinery', 'vehicles'}   # cargo that is inspected before loading


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')


# --------------------------------------------------------------- journey template
def plan_events(origin, destination, via, transfer, category_slug='', special_handling=()):
    """The milestones this shipment needs. Not every shipment gets every milestone:
    - collection only when pickup was requested
    - inspection only for cargo that needs it
    - intermediate stops only when the route has them, transfers only at transfer stops."""
    o, d = f'{origin} terminal', f'{destination} terminal'
    pre = []
    if any('pickup' in h.lower() for h in special_handling):
        pre.append(('collection_scheduled', 'Cargo collection scheduled', 'booked', origin))
    pre.append(('received_origin', 'Cargo received at origin terminal', 'booked', o))
    if category_slug in INSPECTION_SLUGS:
        pre.append(('inspection', 'Cargo inspection completed', 'booked', o))
    pre += [('loading_started', 'Loading started', 'booked', o),
            ('loading_completed', 'Loading completed', 'booked', o),
            ('dispatch_clearance', 'Dispatch clearance completed', 'booked', o)]

    # (code, title, phase, location, nominal hours after dispatch)
    travel, t = [], 0.5
    travel.append(('departed_origin', 'Departed from origin terminal', 'in_transit', o, t))
    stops = list(via)
    # leave a few hours at the end for unloading and final delivery; the rest is split into legs
    leg = 4.0
    for s in stops:
        slug, loc = _slug(s), f'{s} terminal'
        t += leg
        travel.append((f'arrived_{slug}', f'Arrived at {s} terminal', 'in_transit', loc, t))
        if s in transfer:
            travel.append((f'transfer_{slug}', f'Unloading and transfer in progress at {s}', 'in_transit', loc, t + 0.5))
            travel.append((f'transfer_done_{slug}', f'Transshipment completed at {s}', 'in_transit', loc, t + 3))
            t += 3.5
        else:
            t += 1
        travel.append((f'departed_{slug}', f'Departed from {s} terminal', 'in_transit', loc, t))
    t += leg
    travel += [('arrived_destination', 'Arrived at destination terminal', 'in_transit', d, t),
               ('unloading_started', 'Unloading started', 'in_transit', d, t + 0.5),
               ('unloading_completed', 'Unloading completed', 'in_transit', d, t + 2.5),
               ('final_delivery', 'Customer collection or final delivery in progress', 'in_transit', d, t + 3),
               ('delivered', 'Delivered', 'delivered', destination, t + 4)]
    return pre, travel


@transaction.atomic
def build_tracking(shipment, *, via=(), transfer=(), transit_hours=None, category_slug='',
                   special_handling=(), dispatch_at=None, approved_at=None, service_name='', admin=None,
                   booking_ref=''):
    """Create the milestone timeline for a new shipment. Returns the milestones."""
    now = approved_at or timezone.now()
    T = max(float(transit_hours or shipment.planned_transit_hours), 8.0)
    dispatch_at = dispatch_at or now + timedelta(hours=max(2, T * 0.1))
    pre, travel = plan_events(shipment.origin, shipment.destination, list(via), list(transfer),
                              category_slug, list(special_handling))

    rows = [('booking_confirmed', 'Booking confirmed', 'booked', '', now),
            ('allocation_completed', 'Freight allocation completed', 'booked', '', now)]
    gap = (dispatch_at - now) / (len(pre) + 1)                  # spread preparation steps up to dispatch
    for i, (code, title, phase, loc) in enumerate(pre, start=1):
        rows.append((code, title, phase, loc, now + gap * i))
    rows.append(('dispatched', 'Freight dispatched', 'dispatched', f'{shipment.origin} terminal', dispatch_at))
    scale = T / travel[-1][4]                                   # make 'Delivered' land on the planned transit time
    for code, title, phase, loc, hrs in travel:
        rows.append((code, title, phase, loc, dispatch_at + timedelta(hours=hrs * scale)))

    made = []
    for seq, (code, title, phase, loc, when) in enumerate(rows, start=1):
        done = seq <= 2
        made.append(Milestone.objects.create(
            shipment=shipment, sequence=seq, code=code, title=title, name=phase, location=loc,
            expected_at=when, actual_at=now if done else None, started_at=now if done else None, updated_by=admin))
    TrackingUpdate.objects.create(shipment=shipment, milestone=made[0], kind='completed', occurred_at=now,
                                  created_by=admin, message=f'Booking {booking_ref} approved.' if booking_ref else 'Booking confirmed.')
    TrackingUpdate.objects.create(shipment=shipment, milestone=made[1], kind='completed', occurred_at=now,
                                  created_by=admin, message=(f'Allocated to {service_name}. ' if service_name else '')
                                  + f'Planned dispatch {fmt_dt(dispatch_at)}.')
    return made


# --------------------------------------------------------------- admin updates
def _refresh(shipment_pk):
    try:
        from .ml.predictor import refresh_predictions
        s = Shipment.objects.prefetch_related('milestones', 'predictions').get(pk=shipment_pk)
        refresh_predictions([s], force=True)
    except Exception:      # a missing model must never block an operational update
        log.exception('Prediction refresh failed for shipment %s', shipment_pk)


def _check_time(shipment, milestone, occurred_at):
    now = timezone.now()
    if occurred_at > now + timedelta(minutes=5):
        raise ValidationError({'occurred_at': 'The time cannot be in the future.'})
    prev = (Milestone.objects.filter(shipment=shipment, sequence__lt=milestone.sequence)
            .order_by('-sequence').first())
    floor = (prev.actual_at if prev and prev.actual_at else None) or shipment.created_at
    if occurred_at < floor - timedelta(minutes=1):
        raise ValidationError({'occurred_at': f'This cannot be earlier than the previous step ({fmt_dt(floor, year=False)}).'})


@transaction.atomic
def update_milestone(shipment_id, milestone_id, admin, action, message='', location='', occurred_at=None):
    shipment = Shipment.objects.select_for_update().select_related('customer').get(pk=shipment_id)
    milestone = Milestone.objects.select_for_update().get(pk=milestone_id, shipment=shipment)
    message, location = (message or '').strip(), (location or '').strip()
    occurred_at = occurred_at or timezone.now()
    if shipment.status == 'cancelled':
        raise ValidationError({'detail': 'This order was cancelled by the customer. Its tracking is closed.'})

    if action == 'note':
        if len(message) < 3:
            raise ValidationError({'message': 'Write the progress note.'})
        TrackingUpdate.objects.create(shipment=shipment, milestone=milestone, kind='note', message=message,
                                      location=location or milestone.location, occurred_at=occurred_at, created_by=admin)
        return shipment.pk
    if action not in ('start', 'complete'):
        raise ValidationError({'action': 'Choose start, complete or note.'})
    if shipment.status == 'delivered' or milestone.actual_at:
        raise ValidationError({'detail': 'This step is already completed.'})

    nxt = shipment.milestones.filter(actual_at__isnull=True).order_by('sequence').first()
    if nxt.pk != milestone.pk:
        raise ValidationError({'detail': f'Finish the earlier step first: {nxt.display_title}.'})
    _check_time(shipment, milestone, occurred_at)
    if action == 'complete' and milestone.code == 'dispatch_clearance':
        from .payment_services import dispatch_block_message     # goods do not leave until the bill is settled
        invoice = getattr(shipment, 'invoice', None)
        if invoice is not None and not invoice.dispatch_allowed:
            raise ValidationError({'detail': dispatch_block_message(invoice)})

    if action == 'start':
        if milestone.started_at:
            raise ValidationError({'detail': 'This step has already been started.'})
        milestone.started_at, milestone.updated_by = occurred_at, admin
        if location:
            milestone.location = location
        milestone.save()
        TrackingUpdate.objects.create(shipment=shipment, milestone=milestone, kind='started', message=message,
                                      location=milestone.location, occurred_at=occurred_at, created_by=admin)
        return shipment.pk

    milestone.actual_at, milestone.updated_by = occurred_at, admin
    milestone.started_at = milestone.started_at or occurred_at
    if location:
        milestone.location = location
    milestone.save()
    TrackingUpdate.objects.create(shipment=shipment, milestone=milestone, kind='completed', message=message,
                                  location=milestone.location, occurred_at=occurred_at,
                                  delay_hours=milestone.delay_hours, created_by=admin)
    if PHASE_ORDER.index(milestone.name) > PHASE_ORDER.index(shipment.status):
        shipment.status = milestone.name
    if milestone.name == 'delivered':
        shipment.actual_arrival = occurred_at
    shipment.save(update_fields=['status', 'actual_arrival'])

    ref, title = shipment.shipment_id, milestone.display_title
    if milestone.name == 'delivered':
        kind, text = 'shipment_delivered', f'{ref} has been delivered to {shipment.destination}.'
    elif milestone.name == 'dispatched':
        kind, text = 'shipment_dispatched', f'{ref} has been dispatched from {shipment.origin}.'
    else:
        kind, text = 'milestone_completed', f'{ref}: {title}.'
    if message and kind == 'milestone_completed':
        text += f' {message}'
    notify(shipment.customer, text, shipment=shipment, kind=kind, dedupe_key=f'milestone-{milestone.pk}-completed')
    transaction.on_commit(lambda: _refresh(shipment.pk))
    return shipment.pk


@transaction.atomic
def report_exception(shipment_id, admin, category, description, delay_hours=None, new_eta=None, milestone_id=None):
    shipment = Shipment.objects.select_for_update().select_related('customer').get(pk=shipment_id)
    description = (description or '').strip()
    if shipment.status in ('delivered', 'cancelled'):
        raise ValidationError({'detail': f'This shipment is already {shipment.status}.'})
    if category not in dict(OperationalException.CATEGORY_CHOICES):
        raise ValidationError({'category': 'Choose a category from the list.'})
    if len(description) < 10:
        raise ValidationError({'description': 'Explain what happened (at least 10 characters).'})
    if delay_hours is not None and delay_hours <= 0:
        raise ValidationError({'delay_hours': 'The expected delay must be more than zero hours.'})
    if category == 'delay' and delay_hours is None and new_eta is None:
        raise ValidationError({'delay_hours': 'Give the expected delay in hours, or a new arrival time.'})

    old = shipment.latest_estimate
    new = new_eta or (old + timedelta(hours=delay_hours) if delay_hours else None)
    shift = None
    if new:
        if new < timezone.now():
            raise ValidationError({'new_estimated_arrival': 'The new arrival time cannot be in the past.'})
        shift = new - old
        if shift != timedelta(0):
            for m in shipment.milestones.filter(actual_at__isnull=True):     # move the remaining plan
                m.revised_expected_at = m.effective_expected + shift
                m.save(update_fields=['revised_expected_at'])
        shipment.estimated_arrival = new
        shipment.save(update_fields=['estimated_arrival'])
    hours = delay_hours if delay_hours else (round(shift.total_seconds() / 3600, 1) if shift else None)

    milestone = Milestone.objects.filter(pk=milestone_id, shipment=shipment).first() if milestone_id else None
    exc = OperationalException.objects.create(shipment=shipment, milestone=milestone, category=category,
                                              description=description, delay_hours=hours, reported_by=admin)
    TrackingUpdate.objects.create(shipment=shipment, milestone=milestone, kind='delay', message=description,
                                  occurred_at=timezone.now(), delay_hours=hours, old_eta=old if new else None,
                                  new_eta=new, created_by=admin)
    ref = shipment.shipment_id
    notify(shipment.customer, f'{ref} is delayed: {description[:150]}', shipment=shipment,
           kind='shipment_delayed', dedupe_key=f'exception-{exc.pk}-delayed')
    if new and shift:
        notify(shipment.customer, f'{ref}: estimated arrival is now {fmt_dt(new)}.', shipment=shipment,
               kind='eta_changed', dedupe_key=f'exception-{exc.pk}-eta')
    transaction.on_commit(lambda: _refresh(shipment.pk))
    return shipment.pk


@transaction.atomic
def resolve_exception(shipment_id, exception_id, admin, note=''):
    exc = OperationalException.objects.select_for_update().get(pk=exception_id, shipment_id=shipment_id)
    if exc.is_resolved:
        raise ValidationError({'detail': 'This issue is already resolved.'})
    exc.is_resolved, exc.resolved_at, exc.resolution_note = True, timezone.now(), (note or '').strip()
    exc.save()
    TrackingUpdate.objects.create(shipment_id=shipment_id, milestone=exc.milestone, kind='resolved',
                                  message=exc.resolution_note or 'Issue resolved.', occurred_at=exc.resolved_at,
                                  created_by=admin)
    return shipment_id
