"""Cancelling an approved order.

The rule, in plain words:
  - Before the goods are dispatched the customer may cancel.
  - Cancel earlier than CANCELLATION_FREE_HOURS (48) before the planned start: everything paid is refunded.
  - Cancel inside that last window (or after the planned start has passed): the TOKEN is kept, anything paid above it is refunded.
  - Once the goods have been dispatched the order cannot be cancelled here.
The refund itself is sent through the bank by an administrator, who records it (Payment status 'refund_due' until then)."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .booking_services import notify, notify_admins
from .models import BookingEvent, BookingRequest, Invoice, Payment, Shipment, TrackingUpdate
from .payment_services import conf, money, rupees


def free_hours():
    return int(conf('CANCELLATION_FREE_HOURS', 48))


def planned_start(shipment):
    m = next((m for m in shipment.milestones.all() if m.name == 'dispatched'), None)
    return m.effective_expected if m else None


def cancellation_terms(booking, now=None):
    """What would happen if the customer cancelled right now. None when it does not apply."""
    if booking.status != 'approved':
        return None
    shipment = getattr(booking, 'shipment', None)
    if shipment is None:
        return None
    if shipment.status != 'booked':
        return {'allowed': False, 'reason': 'Your goods have already been dispatched, so the order can no longer be cancelled here. Please contact support.'}
    now = now or timezone.now()
    start = planned_start(shipment)
    free_until = start - timedelta(hours=free_hours()) if start else None
    invoice = getattr(booking, 'invoice', None)
    paid = invoice.amount_paid if invoice else Decimal('0')
    token = invoice.token_amount if invoice else Decimal('0')
    late = bool(free_until and now >= free_until)
    retained = min(paid, token) if late else Decimal('0')
    return {'allowed': True, 'planned_start': start, 'free_until': free_until, 'free_hours': free_hours(),
            'token_kept': late, 'token_amount': token, 'paid': paid, 'retained': money(retained), 'refund': money(paid - retained)}


@transaction.atomic
def cancel_order(booking_id, user, reason=''):
    booking = BookingRequest.objects.select_for_update().select_related('customer').get(pk=booking_id)
    if booking.customer_id != user.pk:
        raise PermissionDenied('Only the customer who made this order can cancel it.')
    if booking.status != 'approved':
        raise ValidationError({'detail': f'A {booking.status} order cannot be cancelled.'})
    shipment = Shipment.objects.select_for_update().get(booking=booking)
    invoice = Invoice.objects.select_for_update().filter(booking=booking).first()
    terms = cancellation_terms(BookingRequest.objects.select_related('shipment', 'invoice').get(pk=booking.pk))
    if not terms['allowed']:
        raise ValidationError({'detail': terms['reason']})
    if invoice and Payment.objects.filter(invoice=invoice, status__in=['pending_verification', 'initiated']).exists():
        raise ValidationError({'detail': 'A payment is still being processed. Please wait until it is confirmed, or contact support, then cancel.'})

    reason = (reason or '').strip()[:300]
    now = timezone.now()
    booking.status = 'cancelled'
    booking.save(update_fields=['status', 'updated_at'])
    shipment.status = 'cancelled'
    shipment.save(update_fields=['status'])
    BookingEvent.objects.create(booking=booking, action='cancelled', actor=user, message=reason or 'Cancelled by the customer.')
    TrackingUpdate.objects.create(shipment=shipment, kind='cancelled', occurred_at=now, created_by=user,
                                  message='Order cancelled by the customer.' + (f' {reason}' if reason else ''))

    refund, retained = terms['refund'], terms['retained']
    if invoice:
        invoice.status, invoice.cancelled_at, invoice.retained_amount = 'cancelled', now, retained
        invoice.save(update_fields=['status', 'cancelled_at', 'retained_amount'])
        if refund > 0:
            Payment.objects.create(invoice=invoice, kind='refund', method='bank_transfer', status='refund_due',
                                   claimed_amount=refund, submitted_by=user, admin_note='Refund after cancellation by the customer.')

    ref = shipment.shipment_id
    if refund > 0 and retained > 0:
        text = (f'{ref} was cancelled. {rupees(refund)} will be refunded. The token of {rupees(retained)} is not refundable because the order was '
                f'cancelled within {free_hours()} hours of the planned start.')
    elif refund > 0:
        text = f'{ref} was cancelled. Your payment of {rupees(refund)} will be refunded to your bank account.'
    elif retained > 0:
        text = f'{ref} was cancelled. The token of {rupees(retained)} is not refundable because the order was cancelled within {free_hours()} hours of the planned start.'
    else:
        text = f'{ref} was cancelled. Nothing had been paid, so nothing is owed.'
    notify(booking.customer, text, shipment=shipment, booking=booking, invoice=invoice, kind='order_cancelled', dedupe_key=f'booking-{booking.pk}-cancelled')
    notify_admins(f'{booking.customer.username} cancelled {ref}.' + (f' A refund of {rupees(refund)} must be sent.' if refund > 0 else ''),
                  shipment=shipment, booking=booking, invoice=invoice if refund > 0 else None, kind='order_cancelled_admin',
                  dedupe_key=f'booking-{booking.pk}-cancelled-admin')
    return booking.pk
