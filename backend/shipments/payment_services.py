"""Money rules. Views and serializers stay thin and call these functions.

Defaults below can be changed in settings.py without touching code:
  PAYMENT_TOKEN_PERCENT = 20        the token: share of the total due first (0 or 100 means a single payment)
  PAYMENT_TOKEN_DUE_HOURS = 48      how long after approval the token is due
  CANCELLATION_FREE_HOURS = 48      cancel earlier than this before the planned start and the token is refunded
  PAYMENT_TAX_RATE = '5.00'           percent added to the price. A SAMPLE: set the rate that applies to you
  PAYMENT_ONLINE_MAX = 200000         largest single online payment (card and UPI limits). Bank transfer has no such limit
  PAYMENT_BANK_DETAILS = {...}        where customers send bank transfers"""
import json
import logging
import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .booking_services import notify, notify_admins
from .models import Invoice, Payment, PaymentEvent, PaymentInstallment
from .payment_gateway import get_gateway
from .timefmt import fmt_dt

log = logging.getLogger(__name__)
CENT = Decimal('0.01')
REFERENCE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9/_-]{5,39}$')           # a bank reference (UTR) is 6 to 40 letters and digits
REJECTION_CATEGORIES = [('not_received', 'Money not received in our account'), ('amount_mismatch', 'Amount does not match'),
                        ('invalid_reference', 'Reference number not found'), ('duplicate', 'Already recorded'), ('other', 'Other reason')]


def conf(name, default):
    return getattr(settings, name, default)


def money(v):
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)


def rupees(v):
    return f'₹{Decimal(v):,.2f}'


def bank_details():
    return conf('PAYMENT_BANK_DETAILS', {
        'account_name': 'FreightAI Logistics (SAMPLE DETAILS)', 'bank': 'Sample Bank', 'branch': 'Kochi',
        'account_number': '0000 0000 0000', 'ifsc': 'SAMP0000001', 'note': 'These are sample details for the demonstration.'})


def online_limit():
    return money(conf('PAYMENT_ONLINE_MAX', 200000))


# ----------------------------------------------------------------------------- invoices
def split_total(total, advance_percent):
    """Split a bill into an advance and a balance that add up exactly. A single payment if a split makes no sense."""
    total = money(total)
    if 0 < Decimal(str(advance_percent)) < 100:
        advance = money(total * Decimal(str(advance_percent)) / 100)
        if advance > 0 and total - advance > 0:
            return [advance, total - advance]
    return [total]


@transaction.atomic
def create_invoice(shipment, booking, subtotal, dispatch_at, approved_at=None):
    """Bill an approved booking. The price is the CONFIRMED price the administrator set at approval."""
    approved_at = approved_at or timezone.now()
    subtotal = money(subtotal)
    rate = Decimal(str(conf('PAYMENT_TAX_RATE', '5.00')))
    tax = money(subtotal * rate / 100)
    total = subtotal + tax
    inv = Invoice.objects.create(booking=booking, shipment=shipment, customer=booking.customer, subtotal=subtotal,
                                 tax_rate=rate, tax_amount=tax, total=total, issued_at=approved_at)

    pct = Decimal(str(conf('PAYMENT_TOKEN_PERCENT', 20)))
    parts = split_total(total, pct)
    if len(parts) == 2:
        advance = parts[0]
        first_due = min(approved_at + timedelta(hours=int(conf('PAYMENT_TOKEN_DUE_HOURS', 48))), dispatch_at - timedelta(hours=12))
        first_due = max(first_due, approved_at + timedelta(hours=1))
        second_due = max(dispatch_at - timedelta(hours=6), first_due + timedelta(hours=1))
        plan = [('Token', advance, first_due), ('Balance', total - advance, second_due)]
    else:
        plan = [('Full payment', total, max(dispatch_at - timedelta(hours=12), approved_at + timedelta(hours=1)))]
    for seq, (label, amount, due) in enumerate(plan, start=1):
        PaymentInstallment.objects.create(invoice=inv, sequence=seq, label=label, amount=amount, due_at=due)

    first = plan[0]
    notify(booking.customer, f'Invoice {inv.number} for {rupees(total)} is ready. {first[0]}: {rupees(first[1])} due by {fmt_dt(first[2])}.',
           shipment=shipment, booking=booking, invoice=inv, kind='invoice_issued', dedupe_key=f'invoice-{inv.pk}-issued')
    return inv


def recalc(invoice):
    """Rebuild the totals from the payment records. The records are the truth, not a stored number."""
    rows = Payment.objects.filter(invoice=invoice, status='verified')
    paid = rows.filter(kind='payment').aggregate(t=Sum('verified_amount'))['t'] or Decimal('0')
    refunded = rows.filter(kind='refund').aggregate(t=Sum('verified_amount'))['t'] or Decimal('0')
    net = money(paid - refunded)
    invoice.amount_paid = net
    if invoice.status != 'cancelled':
        invoice.status = 'paid' if net >= invoice.total else 'partially_paid' if net > 0 else 'issued'
    invoice.save(update_fields=['amount_paid', 'status'])
    left = max(net, Decimal('0'))                                  # oldest instalment is filled first
    for inst in invoice.installments.all():
        inst.paid_amount = min(inst.amount, left)
        left -= inst.paid_amount
        inst.save(update_fields=['paid_amount'])
    return invoice


def _receipt_number(prefix, pk):
    return f'{prefix}-{timezone.now().year}-{pk:05d}'


def pending_claims(invoice):
    return Payment.objects.filter(invoice=invoice, kind='payment', status='pending_verification').aggregate(t=Sum('claimed_amount'))['t'] or Decimal('0')


def _parse_amount(value, field='amount'):
    try:
        amount = money(value)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError({field: 'Enter the amount as a number.'})
    if amount <= 0:
        raise ValidationError({field: 'The amount must be more than zero.'})
    return amount


def _lock_invoice(invoice_id):
    return Invoice.objects.select_for_update().select_related('customer').get(pk=invoice_id)


def _check_payable(invoice, user):
    if invoice.customer_id != user.pk:
        raise PermissionDenied('This is not your invoice.')
    if invoice.status in ('paid', 'cancelled'):
        raise ValidationError({'detail': f'This invoice is already {invoice.get_status_display().lower()}.'})


# ----------------------------------------------------------------------------- bank transfer
@transaction.atomic
def submit_bank_payment(invoice_id, user, amount, reference, paid_on, note=''):
    """The customer has sent a bank transfer and tells us the details. An administrator checks it against the bank statement."""
    invoice = _lock_invoice(invoice_id)
    _check_payable(invoice, user)
    amount = _parse_amount(amount)
    reference = (reference or '').strip()
    if not REFERENCE.match(reference):
        raise ValidationError({'reference': 'Enter the bank reference (UTR) exactly as on your bank receipt: 6 to 40 letters and numbers.'})
    today = timezone.localdate()
    if paid_on > today:
        raise ValidationError({'paid_on': 'The payment date cannot be in the future.'})
    if paid_on < timezone.localtime(invoice.issued_at).date():
        raise ValidationError({'paid_on': 'The payment cannot be dated before the invoice was issued.'})
    room = invoice.balance_due - pending_claims(invoice)
    if amount > room:
        raise ValidationError({'amount': f'Only {rupees(max(room, 0))} is left to pay on this invoice '
                                         f'({rupees(pending_claims(invoice))} is already waiting for verification).'})
    clash = Payment.objects.filter(method='bank_transfer', reference__iexact=reference, status__in=['pending_verification', 'verified'])
    if clash.exists():
        raise ValidationError({'reference': 'This bank reference has already been submitted.'})

    p = Payment.objects.create(invoice=invoice, method='bank_transfer', status='pending_verification', claimed_amount=amount,
                               reference=reference, paid_on=paid_on, customer_note=(note or '').strip()[:500], submitted_by=invoice.customer)
    notify(invoice.customer, f'We received your payment details for {invoice.number} ({rupees(amount)}). We will confirm once it shows in our bank account.',
           invoice=invoice, kind='payment_submitted', dedupe_key=f'payment-{p.pk}-submitted')
    notify_admins(f'{invoice.customer.username} reported a bank transfer of {rupees(amount)} for {invoice.number}. Please verify it.',
                  invoice=invoice, kind='payment_to_verify', dedupe_key=f'payment-{p.pk}-to-verify')
    return p


@transaction.atomic
def verify_payment(payment_id, admin, received_amount=None, note=''):
    p = Payment.objects.select_for_update().get(pk=payment_id)
    if p.status != 'pending_verification' or p.kind != 'payment':
        raise ValidationError({'detail': f'Only a payment waiting for verification can be verified. This one is: {p.get_status_display().lower()}.'})
    invoice = _lock_invoice(p.invoice_id)
    received = _parse_amount(received_amount if received_amount not in (None, '') else p.claimed_amount, 'received_amount')
    if received > invoice.balance_due:
        raise ValidationError({'received_amount': f'More than the {rupees(invoice.balance_due)} still due on this invoice. Record the part that is owed, '
                                                  'and refund the extra separately.'})
    p.status, p.verified_amount, p.verified_by, p.verified_at = 'verified', received, admin, timezone.now()
    p.admin_note = (note or '').strip()
    p.receipt_number = _receipt_number('REC', p.pk)
    p.save()
    _after_money_in(invoice, p)
    return p


@transaction.atomic
def reject_payment(payment_id, admin, category, reason):
    reason = (reason or '').strip()
    if category not in dict(REJECTION_CATEGORIES):
        raise ValidationError({'category': 'Choose a reason from the list.'})
    if len(reason) < 10:
        raise ValidationError({'reason': 'Explain to the customer why it was not accepted (at least 10 characters).'})
    p = Payment.objects.select_for_update().select_related('invoice__customer').get(pk=payment_id)
    if p.status != 'pending_verification' or p.kind != 'payment':
        raise ValidationError({'detail': f'Only a payment waiting for verification can be rejected. This one is: {p.get_status_display().lower()}.'})
    p.status, p.verified_by, p.verified_at = 'rejected', admin, timezone.now()
    p.rejection_reason = f'{dict(REJECTION_CATEGORIES)[category]}. {reason}'
    p.save()
    notify(p.invoice.customer, f'Your payment of {rupees(p.claimed_amount)} for {p.invoice.number} was not accepted: {p.rejection_reason}',
           invoice=p.invoice, kind='payment_rejected', dedupe_key=f'payment-{p.pk}-rejected')
    return p


def _after_money_in(invoice, payment):
    """Shared by bank verification and the gateway: update totals, then tell the customer."""
    recalc(invoice)
    invoice.refresh_from_db()
    amount = payment.verified_amount
    if invoice.status == 'paid':
        text = f'Payment of {rupees(amount)} received. {invoice.number} is paid in full. Receipt {payment.receipt_number}.'
    else:
        text = f'Payment of {rupees(amount)} received for {invoice.number}. {rupees(invoice.balance_due)} is still due. Receipt {payment.receipt_number}.'
    notify(invoice.customer, text, invoice=invoice, kind='payment_verified', dedupe_key=f'payment-{payment.pk}-verified')
    if invoice.amount_paid > invoice.total:
        notify_admins(f'{invoice.number} was overpaid by {rupees(invoice.amount_paid - invoice.total)}. A refund is needed.',
                      invoice=invoice, kind='payment_overpaid', dedupe_key=f'invoice-{invoice.pk}-overpaid-{payment.pk}')


# ----------------------------------------------------------------------------- online payment
@transaction.atomic
def start_online_payment(invoice_id, user, amount=None):
    invoice = _lock_invoice(invoice_id)
    _check_payable(invoice, user)                      # who you are comes before what is switched on
    gateway = get_gateway()
    if gateway is None:
        raise ValidationError({'detail': 'Online payment is not available. Please pay by bank transfer.'})
    room = invoice.balance_due
    amount = _parse_amount(amount) if amount not in (None, '') else min(room, online_limit())
    if amount > room:
        raise ValidationError({'amount': f'Only {rupees(room)} is left to pay on this invoice.'})
    if amount > online_limit():
        raise ValidationError({'amount': f'Online payment is limited to {rupees(online_limit())} each time. Pay a smaller amount now, or use bank transfer.'})
    Payment.objects.filter(invoice=invoice, method='online', status='initiated').update(status='failed', rejection_reason='Replaced by a newer attempt.')
    return Payment.objects.create(invoice=invoice, method='online', status='initiated', claimed_amount=amount, submitted_by=invoice.customer,
                                  gateway_order_id=gateway.create_order(amount))


def handle_gateway_message(raw_body: bytes, signature: str):
    """The ONE place gateway results are accepted. Returns (http status, result word).
    Used by the real webhook URL and by the demo gateway, so the demo exercises the same checks."""
    gateway = get_gateway()
    if gateway is None:
        return 404, 'disabled'
    if not gateway.verify(raw_body, signature):
        log.warning('Payment message with a bad signature was refused')
        return 400, 'bad_signature'
    try:
        event = json.loads(raw_body)
        event_id, order_id = str(event['event_id']), str(event['order_id'])
        kind = event['type']
    except (ValueError, KeyError, TypeError):
        return 400, 'malformed'
    return 200, _apply_event(event, event_id, order_id, kind)


@transaction.atomic
def _apply_event(event, event_id, order_id, kind):
    row, created = PaymentEvent.objects.get_or_create(event_id=event_id, defaults={'payload': json.dumps(event, sort_keys=True)})
    if not created:
        return 'duplicate'                                       # the gateway retried: do nothing a second time
    p = Payment.objects.select_for_update().filter(method='online', gateway_order_id=order_id).first()
    if p is None:
        result = 'unknown_order'
    elif p.status != 'initiated':
        result = 'ignored_state'
    elif kind == 'payment.captured':
        invoice = _lock_invoice(p.invoice_id)
        try:
            amount = money(event['amount'])
        except (InvalidOperation, KeyError, ValueError):
            amount = None
        if amount != p.claimed_amount or event.get('currency') != invoice.currency:
            p.status, p.rejection_reason = 'failed', 'The amount or currency did not match the order, so it was not credited.'
            p.save()
            notify_admins(f'Gateway reported a payment for {invoice.number} that does not match the order. Check it by hand.',
                          invoice=invoice, kind='payment_mismatch', dedupe_key=f'event-{event_id}-mismatch')
            result = 'amount_mismatch'
        else:
            p.status, p.verified_amount, p.reference = 'verified', amount, str(event.get('payment_id', ''))[:64]
            p.verified_at, p.receipt_number = timezone.now(), _receipt_number('REC', p.pk)
            p.save()
            _after_money_in(invoice, p)
            result = 'captured'
    elif kind == 'payment.failed':
        p.status, p.rejection_reason = 'failed', str(event.get('error') or 'The payment did not go through.')[:300]
        p.save()
        notify(p.invoice.customer, f'Your online payment for {p.invoice.number} did not go through. You have not been charged. Please try again or use bank transfer.',
               invoice=p.invoice, kind='payment_failed', dedupe_key=f'payment-{p.pk}-failed')
        result = 'failed'
    else:
        result = 'ignored_type'
    row.result = result
    row.save(update_fields=['result'])
    return result


def simulate_gateway(payment_id, user, outcome, reason='card_declined'):
    """Demo only: do what the real gateway would, by sending ourselves a signed message."""
    p = Payment.objects.select_related('invoice').get(pk=payment_id)
    if p.invoice.customer_id != user.pk:
        raise PermissionDenied('This is not your payment.')
    gateway = get_gateway()
    if gateway is None or gateway.name != 'simulated':
        raise ValidationError({'detail': 'The demo gateway is switched off.'})
    if outcome not in ('success', 'failure'):
        raise ValidationError({'outcome': 'Choose success or failure.'})
    if p.method != 'online' or p.status != 'initiated':
        raise ValidationError({'detail': 'This payment is not waiting at the gateway.'})
    body, signature = gateway.build_event(p, outcome, reason)
    handle_gateway_message(body, signature)
    return p.pk


# ----------------------------------------------------------------------------- refunds, overrides, reminders
@transaction.atomic
def record_refund(invoice_id, admin, amount, reason):
    invoice = _lock_invoice(invoice_id)
    amount = _parse_amount(amount)
    reason = (reason or '').strip()
    if len(reason) < 10:
        raise ValidationError({'reason': 'Explain the refund (at least 10 characters).'})
    if amount > invoice.amount_paid:
        raise ValidationError({'amount': f'Only {rupees(invoice.amount_paid)} has been paid, so that is the most that can be refunded.'})
    p = Payment.objects.create(invoice=invoice, kind='refund', method='bank_transfer', status='verified', claimed_amount=amount,
                               verified_amount=amount, admin_note=reason, submitted_by=admin, verified_by=admin, verified_at=timezone.now())
    p.receipt_number = _receipt_number('RFN', p.pk)
    p.save(update_fields=['receipt_number'])
    recalc(invoice)
    notify(invoice.customer, f'A refund of {rupees(amount)} was recorded for {invoice.number}: {reason}',
           invoice=invoice, kind='payment_refunded', dedupe_key=f'payment-{p.pk}-refunded')
    return p


@transaction.atomic
def allow_dispatch_unpaid(invoice_id, admin, reason):
    reason = (reason or '').strip()
    if len(reason) < 10:
        raise ValidationError({'reason': 'Record why dispatch is allowed before full payment (at least 10 characters).'})
    invoice = _lock_invoice(invoice_id)
    if invoice.status == 'paid':
        raise ValidationError({'detail': 'This invoice is already paid.'})
    invoice.dispatch_override_reason, invoice.dispatch_override_by, invoice.dispatch_override_at = reason, admin, timezone.now()
    invoice.save(update_fields=['dispatch_override_reason', 'dispatch_override_by', 'dispatch_override_at'])
    return invoice


def dispatch_block_message(invoice):
    return (f'Payment is required before dispatch clearance. {rupees(invoice.balance_due)} is still unpaid on {invoice.number}. '
            'Verify the customer\'s payment, or record a dispatch override with a reason on the invoice.')


@transaction.atomic
def complete_refund(payment_id, admin, reference, note=''):
    """An administrator has sent a refund through the bank and records it here."""
    reference = (reference or '').strip()
    if not REFERENCE.match(reference):
        raise ValidationError({'reference': 'Enter the bank reference of the refund transfer: 6 to 40 letters and numbers.'})
    p = Payment.objects.select_for_update().select_related('invoice__customer').get(pk=payment_id)
    if p.kind != 'refund' or p.status != 'refund_due':
        raise ValidationError({'detail': 'This is not a refund waiting to be paid.'})
    p.status, p.verified_amount, p.reference = 'verified', p.claimed_amount, reference
    p.verified_by, p.verified_at, p.admin_note = admin, timezone.now(), (note or '').strip()[:500]
    p.receipt_number = _receipt_number('RFN', p.pk)
    p.save()
    recalc(p.invoice)
    notify(p.invoice.customer, f'Your refund of {rupees(p.verified_amount)} for {p.invoice.number} has been sent (bank reference {reference}).',
           invoice=p.invoice, kind='payment_refunded', dedupe_key=f'payment-{p.pk}-refunded')
    return p


def check_payments_due():
    """Remind once when an instalment is due within a day, and once when it is overdue."""
    now = timezone.now()
    soon = (PaymentInstallment.objects.select_related('invoice__customer')
            .filter(due_at__lt=now + timedelta(hours=24)).exclude(invoice__status__in=['paid', 'cancelled'])
            .filter(paid_amount__lt=F('amount')))
    count = 0
    for i in soon:
        inv = i.invoice
        if i.due_at < now:
            text = f'{inv.number}: the {i.label.lower()} payment of {rupees(i.remaining)} was due on {fmt_dt(i.due_at)} and is overdue.'
            if notify(inv.customer, text, invoice=inv, kind='payment_overdue', dedupe_key=f'installment-{i.pk}-overdue'):
                notify_admins(f'{inv.customer.username}: {inv.number} {i.label.lower()} payment is overdue ({rupees(i.remaining)}).',
                              invoice=inv, kind='payment_overdue', dedupe_key=f'installment-{i.pk}-overdue-admin')
                count += 1
        else:
            text = f'{inv.number}: the {i.label.lower()} payment of {rupees(i.remaining)} is due by {fmt_dt(i.due_at)}.'
            notify(inv.customer, text, invoice=inv, kind='payment_due_soon', dedupe_key=f'installment-{i.pk}-soon')
    return count


def summary_for(user):
    if user.role == 'admin':
        open_inv = Invoice.objects.filter(status__in=['issued', 'partially_paid'])
        return {'to_verify': Payment.objects.filter(status='pending_verification').count(),
                'refunds_due': Payment.objects.filter(status='refund_due').count(),
                'outstanding': float(sum(i.balance_due for i in open_inv)),
                'overdue': sum(1 for i in open_inv.prefetch_related('installments') if i.is_overdue),
                'open_invoices': open_inv.count()}
    mine = Invoice.objects.filter(customer=user, status__in=['issued', 'partially_paid']).prefetch_related('installments')
    return {'due': len(mine), 'outstanding': float(sum(i.balance_due for i in mine)), 'overdue': sum(1 for i in mine if i.is_overdue)}
