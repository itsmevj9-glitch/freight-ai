"""Cancelling an approved order: the token rule, the refund trail, and a cancelled order being closed everywhere."""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from .booking_services import capacity_info
from .models import (BookingEvent, BookingRequest, CargoCategory, Invoice, Milestone, Notification, Payment,
                     PaymentInstallment, RouteOption, Shipment, TrackingUpdate)
from .payment_services import check_payments_due, submit_bank_payment, verify_payment
from .services import check_overdue
from .testing import BaseAPITestCase, settle_invoice
from .tracking_services import update_milestone

User = get_user_model()
D = Decimal


class CancellationTests(BaseAPITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        mk = lambda n, **k: User.objects.create_user(n, f'{n}@x.com', 'Pass12345!', **k)
        cls.c1, cls.c2, cls.admin, cls.admin2 = mk('c1'), mk('c2'), mk('boss', role='admin'), mk('boss2', role='admin')

    # ------------------------------------------------------------ helpers
    def order(self, starts_in_hours=120, user=None):
        """An approved order whose shipment is planned to start `starts_in_hours` from now."""
        user = user or self.c1
        start = timezone.now() + timedelta(hours=starts_in_hours)
        route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')
        self.client.force_authenticate(user)
        r = self.client.post('/api/bookings/', dict(cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice',
                             quantity=10, total_weight_kg='5000', route=route.pk,
                             preferred_dispatch_date=timezone.localdate(start).isoformat()), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.client.force_authenticate(self.admin)
        r = self.client.post(f"/api/bookings/{r.json()['id']}/approve/", {'dispatch_at': start.isoformat()}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return BookingRequest.objects.select_related('shipment', 'invoice').get(pk=r.json()['id'])

    def pay(self, inv, amount):
        p = submit_bank_payment(inv.pk, inv.customer, amount, 'TST' + uuid.uuid4().hex[:12].upper(), timezone.localtime(inv.issued_at).date())
        return verify_payment(p.pk, self.admin)

    def cancel(self, booking, user=None, reason=''):
        self.client.force_authenticate(user or booking.customer)
        return self.client.post(f'/api/bookings/{booking.pk}/cancel/', {'reason': reason}, format='json')

    def terms(self, booking):
        self.client.force_authenticate(booking.customer)
        return self.client.get(f'/api/bookings/{booking.pk}/').json()['cancellation']

    # ------------------------------------------------------------ the rule
    def test_far_ahead_the_customer_gets_everything_back(self):
        b = self.order(120)
        self.pay(b.invoice, b.invoice.token_amount)
        t = self.terms(b)
        self.assertEqual((t['allowed'], t['token_kept']), (True, False))
        self.assertEqual((D(t['retained']), D(t['refund'])), (D('0.00'), b.invoice.token_amount))
        self.assertEqual(t['free_hours'], 48)

    def test_inside_the_last_48_hours_the_token_is_kept(self):
        b = self.order(30)
        self.pay(b.invoice, b.invoice.token_amount)
        t = self.terms(b)
        self.assertEqual((t['token_kept'], D(t['retained']), D(t['refund'])), (True, b.invoice.token_amount, D('0.00')))

    def test_the_48_hour_line_is_exact(self):
        self.assertFalse(self.terms(self.order(49))['token_kept'])                  # an hour outside the window
        self.assertTrue(self.terms(self.order(47))['token_kept'])                   # an hour inside it

    @override_settings(CANCELLATION_FREE_HOURS=24)
    def test_the_window_is_a_setting(self):
        self.assertFalse(self.terms(self.order(30))['token_kept'])
        self.assertTrue(self.terms(self.order(20))['token_kept'])

    @override_settings(PAYMENT_TOKEN_PERCENT=10)
    def test_the_token_share_is_a_setting(self):
        b = self.order(30)
        self.assertEqual(b.invoice.token_amount, (b.invoice.total * D('0.10')).quantize(D('0.01')))

    # ------------------------------------------------------------ what cancelling does
    def test_free_cancellation_refunds_what_was_paid(self):
        b = self.order(120)
        self.pay(b.invoice, b.invoice.token_amount)
        r = self.cancel(b, reason='Plans changed')
        self.assertEqual(r.status_code, 200, r.content)
        b.refresh_from_db()
        inv = Invoice.objects.get(pk=b.invoice.pk)
        s = Shipment.objects.get(pk=b.shipment.pk)
        self.assertEqual((b.status, s.status, inv.status), ('cancelled', 'cancelled', 'cancelled'))
        refund = Payment.objects.get(invoice=inv, kind='refund')
        self.assertEqual((refund.status, refund.claimed_amount), ('refund_due', inv.token_amount))
        self.assertEqual((inv.retained_amount, inv.balance_due), (D('0.00'), D('0.00')))
        self.assertIsNotNone(inv.cancelled_at)
        n = Notification.objects.get(user=self.c1, kind='order_cancelled')
        self.assertIn('will be refunded', n.message)
        self.assertNotIn('not refundable', n.message)
        self.assertEqual(Notification.objects.filter(kind='order_cancelled_admin').count(), 2)
        self.assertEqual(BookingEvent.objects.filter(booking=b, action='cancelled').get().message, 'Plans changed')
        self.assertEqual(TrackingUpdate.objects.filter(shipment=s, kind='cancelled').count(), 1)

    def test_late_cancellation_keeps_the_token(self):
        b = self.order(30)
        self.pay(b.invoice, b.invoice.token_amount)
        self.assertEqual(self.cancel(b).status_code, 200)
        inv = Invoice.objects.get(pk=b.invoice.pk)
        self.assertEqual(inv.retained_amount, inv.token_amount)
        self.assertFalse(Payment.objects.filter(invoice=inv, kind='refund').exists())          # nothing to send back
        n = Notification.objects.get(user=self.c1, kind='order_cancelled')
        self.assertIn('not refundable', n.message)
        self.assertIn('48 hours', n.message)

    def test_late_cancellation_still_refunds_everything_above_the_token(self):
        b = self.order(30)
        self.pay(b.invoice, b.invoice.total)                                                    # token and balance both paid
        self.cancel(b)
        inv = Invoice.objects.get(pk=b.invoice.pk)
        refund = Payment.objects.get(invoice=inv, kind='refund')
        self.assertEqual((inv.retained_amount, refund.claimed_amount), (inv.token_amount, inv.total - inv.token_amount))

    def test_nothing_paid_means_nothing_to_refund_or_keep(self):
        b = self.order(30)
        self.assertEqual(self.cancel(b).status_code, 200)
        inv = Invoice.objects.get(pk=b.invoice.pk)
        self.assertEqual((inv.status, inv.retained_amount, Payment.objects.filter(kind='refund').count()), ('cancelled', 0, 0))
        self.assertIn('Nothing had been paid', Notification.objects.get(user=self.c1, kind='order_cancelled').message)

    # ------------------------------------------------------------ who and when
    def test_it_cannot_be_cancelled_once_the_goods_are_dispatched(self):
        b = self.order(120)
        settle_invoice(b.invoice, self.admin)
        s = b.shipment
        while Shipment.objects.get(pk=s.pk).status != 'dispatched':
            m = s.milestones.filter(actual_at__isnull=True).order_by('sequence').first()
            update_milestone(s.pk, m.pk, self.admin, 'complete')
        r = self.cancel(b)
        self.assertEqual(r.status_code, 400)
        self.assertIn('already been dispatched', r.json()['detail'])
        self.assertFalse(self.terms(b)['allowed'])
        self.assertEqual(BookingRequest.objects.get(pk=b.pk).status, 'approved')

    def test_a_payment_in_progress_blocks_cancelling(self):
        b = self.order(120)
        submit_bank_payment(b.invoice.pk, self.c1, 100, 'TSTPENDING001', timezone.localtime(b.invoice.issued_at).date())
        r = self.cancel(b)
        self.assertEqual(r.status_code, 400)
        self.assertIn('still being processed', r.json()['detail'])

    def test_only_the_customer_who_owns_the_order_can_cancel(self):
        b = self.order(120)
        self.assertEqual(self.cancel(b, user=self.admin).status_code, 403)
        self.assertEqual(self.cancel(b, user=self.c2).status_code, 404)
        self.assertEqual(BookingRequest.objects.get(pk=b.pk).status, 'approved')

    def test_it_can_only_be_cancelled_once(self):
        b = self.order(120)
        self.assertEqual(self.cancel(b).status_code, 200)
        self.assertEqual(self.cancel(b).status_code, 400)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='order_cancelled').count(), 1)

    def test_a_request_not_yet_approved_is_still_cancelled_the_old_way(self):
        route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')
        self.client.force_authenticate(self.c1)
        bid = self.client.post('/api/bookings/', dict(cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice', quantity=1,
                               total_weight_kg='1000', route=route.pk, preferred_dispatch_date=(timezone.localdate() + timedelta(days=3)).isoformat()), format='json').json()['id']
        self.assertEqual(self.client.post(f'/api/bookings/{bid}/cancel/').json()['status'], 'cancelled')

    # ------------------------------------------------------------ a cancelled order is closed
    def test_a_cancelled_order_is_closed_everywhere(self):
        b = self.order(120)
        self.pay(b.invoice, b.invoice.token_amount)
        self.cancel(b)
        s = Shipment.objects.get(pk=b.shipment.pk)
        m = s.milestones.filter(actual_at__isnull=True).order_by('sequence').first()
        self.client.force_authenticate(self.admin)
        r = self.client.post(f'/api/shipments/{s.pk}/milestones/{m.pk}/update/', {'action': 'complete'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('cancelled', r.json()['detail'])
        self.assertEqual(self.client.post(f'/api/shipments/{s.pk}/milestones/{m.pk}/update/', {'action': 'note', 'message': 'hello'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/shipments/{s.pk}/exceptions/', {'category': 'weather', 'description': 'Heavy rain on the line.', 'delay_hours': 3}, format='json').status_code, 400)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        self.assertEqual((d['status'], d['prediction'], d['is_overdue']), ('cancelled', None, False))
        self.assertTrue(all(x['state'] in ('completed', 'cancelled') for x in d['milestones']))
        self.assertEqual(d['payment']['status'], 'cancelled')

    def test_a_cancelled_invoice_cannot_be_paid_or_chased(self):
        b = self.order(120)
        self.cancel(b)
        inv = Invoice.objects.get(pk=b.invoice.pk)
        self.client.force_authenticate(self.c1)
        self.assertEqual(self.client.post(f'/api/invoices/{inv.pk}/pay-bank/', {'amount': '10', 'reference': 'TSTLATE00001', 'paid_on': timezone.localdate().isoformat()}, format='json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/invoices/{inv.pk}/pay-online/', {}, format='json').status_code, 400)
        Milestone.objects.filter(shipment=b.shipment, actual_at__isnull=True).update(expected_at=timezone.now() - timedelta(days=1))
        PaymentInstallment.objects.filter(invoice=inv).update(due_at=timezone.now() - timedelta(days=1))
        self.assertEqual((check_overdue(), check_payments_due()), (0, 0))

    def test_the_dashboard_counts_it_as_cancelled_not_active(self):
        b = self.order(120)
        self.order(120, user=self.c1)
        self.cancel(b)
        self.client.force_authenticate(self.c1)
        stats = self.client.get('/api/dashboard/').json()['stats']
        self.assertEqual((stats['total'], stats['active'], stats['completed'], stats['cancelled']), (2, 1, 0, 1))

    def test_cancelling_frees_the_capacity(self):
        b = self.order(120)
        before = capacity_info(b.route, b.preferred_dispatch_date, 5)['remaining_tonnes']
        self.cancel(b)
        self.assertGreater(capacity_info(b.route, b.preferred_dispatch_date, 5)['remaining_tonnes'], before)

    # ------------------------------------------------------------ the refund
    def test_an_administrator_records_the_refund_once_it_is_sent(self):
        b = self.order(120)
        self.pay(b.invoice, b.invoice.token_amount)
        self.cancel(b)
        refund = Payment.objects.get(kind='refund')
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get('/api/invoices/summary/').json()['refunds_due'], 1)
        self.assertEqual(self.client.post(f'/api/payments/{refund.pk}/complete-refund/', {'reference': '12'}, format='json').status_code, 400)
        self.client.force_authenticate(self.c1)
        self.assertEqual(self.client.post(f'/api/payments/{refund.pk}/complete-refund/', {'reference': 'IMPS2026110901'}, format='json').status_code, 403)
        self.client.force_authenticate(self.admin)
        r = self.client.post(f'/api/payments/{refund.pk}/complete-refund/', {'reference': 'IMPS2026110901', 'note': 'Sent from the current account'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['status'], D(r.json()['verified_amount'])), ('verified', b.invoice.token_amount))
        self.assertRegex(r.json()['receipt_number'], r'^RFN-\d{4}-\d{5}$')
        inv = Invoice.objects.get(pk=b.invoice.pk)
        self.assertEqual((inv.status, inv.amount_paid), ('cancelled', D('0.00')))              # everything was refunded
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_refunded').count(), 1)
        self.assertEqual(self.client.post(f'/api/payments/{refund.pk}/complete-refund/', {'reference': 'IMPS2026110902'}, format='json').status_code, 400)
        self.assertEqual(self.client.get('/api/invoices/summary/').json()['refunds_due'], 0)

    def test_after_a_late_cancellation_the_kept_token_stays_on_the_books(self):
        b = self.order(30)
        self.pay(b.invoice, b.invoice.total)
        self.cancel(b)
        refund = Payment.objects.get(kind='refund')
        self.client.force_authenticate(self.admin)
        self.client.post(f'/api/payments/{refund.pk}/complete-refund/', {'reference': 'NEFT2026110901'}, format='json')
        inv = Invoice.objects.get(pk=b.invoice.pk)
        self.assertEqual(inv.amount_paid, inv.token_amount)                                    # only the token is left
        self.assertEqual(inv.retained_amount, inv.token_amount)
