import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from .models import (BookingRequest, CargoCategory, Invoice, Notification, Payment, PaymentEvent, PaymentInstallment,
                     RouteOption, Shipment)
from .payment_gateway import SIGNATURE_HEADER, get_gateway
from .payment_services import check_payments_due, money, split_total
from .testing import BaseAPITestCase, settle_invoice
from .tracking_services import update_milestone

User = get_user_model()
D = Decimal
WEBHOOK = '/api/payments/webhook/'


@override_settings(ALLOW_SIMULATED_PAYMENTS=True)         # the demo gateway is off by default when DEBUG is off, as in production
class PaymentTests(BaseAPITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        mk = lambda n, **k: User.objects.create_user(n, f'{n}@x.com', 'Pass12345!', **k)
        cls.c1, cls.c2, cls.admin = mk('c1'), mk('c2'), mk('boss', role='admin')
        cls.admin2 = mk('boss2', role='admin')
        cls.day = timezone.localdate() + timedelta(days=3)

    # ---------------------------------------------------------------- helpers
    def new_invoice(self, user=None, weight='5000', service='express'):
        user = user or self.c1
        route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type=service)
        self.client.force_authenticate(user)
        r = self.client.post('/api/bookings/', dict(cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice',
                             quantity=10, total_weight_kg=weight, route=route.pk, preferred_dispatch_date=self.day.isoformat()), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.client.force_authenticate(self.admin)
        r = self.client.post(f"/api/bookings/{r.json()['id']}/approve/", {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return Invoice.objects.get(booking_id=r.json()['id'])

    def issue_date(self, inv):
        return timezone.localtime(inv.issued_at).date()

    def pay_bank(self, inv, amount, ref='UTR000000001', user=None, paid_on=None):
        self.client.force_authenticate(user or inv.customer)
        return self.client.post(f'/api/invoices/{inv.pk}/pay-bank/', {'amount': str(amount), 'reference': ref,
                                'paid_on': (paid_on or self.issue_date(inv)).isoformat(), 'note': 'From my business account'}, format='json')

    def admin_post(self, url, body=None, user=None):
        self.client.force_authenticate(user or self.admin)
        return self.client.post(url, body or {}, format='json')

    def signed(self, event, key_event=None):
        g = get_gateway()
        body = json.dumps(event, sort_keys=True).encode()
        return body, g.sign(json.dumps(key_event if key_event is not None else event, sort_keys=True).encode())

    def send(self, body, signature):
        self.client.force_authenticate(None)
        return self.client.generic('POST', WEBHOOK, body, content_type='application/json', **{'HTTP_' + SIGNATURE_HEADER.upper().replace('-', '_'): signature})

    def start_online(self, inv, amount=None, user=None):
        self.client.force_authenticate(user or inv.customer)
        return self.client.post(f'/api/invoices/{inv.pk}/pay-online/', {'amount': str(amount)} if amount else {}, format='json')

    def event_for(self, payment, kind='payment.captured', amount=None, event_id=None):
        return {'event_id': event_id or f'evt_{payment.pk}_{kind}', 'type': kind, 'order_id': payment.gateway_order_id, 'payment_id': 'pay_test123',
                'amount': str(amount if amount is not None else payment.claimed_amount), 'currency': 'INR'}

    # ---------------------------------------------------------------- the invoice
    def test_approval_issues_an_invoice_with_the_confirmed_price_and_tax(self):
        inv = self.new_invoice()
        self.assertRegex(inv.number, r'^INV-\d{4}-\d{5}$')
        booking = BookingRequest.objects.get(pk=inv.booking_id)
        self.assertEqual(inv.subtotal, booking.confirmed_cost)
        self.assertEqual(inv.tax_amount, money(inv.subtotal * D('5.00') / 100))
        self.assertEqual(inv.total, inv.subtotal + inv.tax_amount)
        self.assertEqual((inv.status, inv.amount_paid, inv.customer), ('issued', 0, self.c1))
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='invoice_issued').count(), 1)

    def test_two_instalments_add_up_exactly_and_fall_due_in_order(self):
        inv = self.new_invoice()
        a, b = inv.installments.all()
        self.assertEqual((a.label, b.label), ('Token', 'Balance'))
        self.assertEqual(a.amount + b.amount, inv.total)                        # not a paisa lost
        self.assertEqual(a.amount, money(inv.total * D('0.2')))                  # the token is 20% unless settings say otherwise
        self.assertLess(a.due_at, b.due_at)
        dispatch = inv.shipment.milestones.get(code='dispatched').expected_at
        self.assertLessEqual(b.due_at, dispatch)                                 # the balance is due before the goods leave

    def test_splitting_a_bill_never_loses_or_invents_a_paisa(self):
        import random
        rnd = random.Random(7)
        totals = [D('0.01'), D('0.02'), D('0.99'), D('1.00'), D('7.01'), D('1000.01'), D('33333.33')] + \
                 [D(rnd.randint(1, 99999999)) / 100 for _ in range(3000)]
        for total in totals:
            for pct in (0, 1, 30, 33, 50, 66.7, 99, 100):
                parts = split_total(total, pct)
                self.assertEqual(sum(parts), money(total), (total, pct))
                self.assertTrue(all(x > 0 for x in parts), (total, pct, parts))
                self.assertIn(len(parts), (1, 2))

    @override_settings(PAYMENT_TOKEN_PERCENT=100)
    def test_settings_can_require_one_payment_in_full(self):
        inv = self.new_invoice()
        (only,) = inv.installments.all()
        self.assertEqual((only.label, only.amount), ('Full payment', inv.total))

    @override_settings(PAYMENT_TOKEN_PERCENT=30, PAYMENT_TAX_RATE='18.00')
    def test_token_share_and_tax_rate_come_from_settings(self):
        inv = self.new_invoice()
        self.assertEqual(inv.tax_rate, D('18.00'))
        self.assertEqual(inv.installments.first().amount, money(inv.total * D('0.30')))

    def test_customers_only_see_their_own_invoices(self):
        inv = self.new_invoice()
        self.client.force_authenticate(self.c2)
        self.assertEqual(self.client.get('/api/invoices/').json(), [])
        self.assertEqual(self.client.get(f'/api/invoices/{inv.pk}/').status_code, 404)
        self.assertEqual(self.client.get('/api/payments/').json(), [])
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.client.get('/api/invoices/').json()), 1)

    def test_the_booking_and_shipment_show_what_is_owed(self):
        inv = self.new_invoice()
        self.client.force_authenticate(self.c1)
        b = self.client.get(f'/api/bookings/{inv.booking_id}/').json()
        self.assertEqual((b['invoice_pk'], b['invoice_status']), (inv.pk, 'issued'))
        s = self.client.get(f'/api/shipments/{inv.shipment_id}/').json()['payment']
        self.assertEqual((s['dispatch_allowed'], s['status']), (False, 'issued'))
        self.assertEqual(D(str(s['balance_due'])), inv.total)

    # ---------------------------------------------------------------- bank transfer
    def test_reported_bank_transfer_does_not_count_until_verified(self):
        inv = self.new_invoice()
        r = self.pay_bank(inv, inv.installments.first().amount)
        self.assertEqual(r.status_code, 200, r.content)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.amount_paid), ('issued', 0))
        p = Payment.objects.get()
        self.assertEqual((p.status, p.method), ('pending_verification', 'bank_transfer'))
        self.assertEqual(Notification.objects.filter(kind='payment_to_verify').count(), 2)     # both admins
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_submitted').count(), 1)

    def test_bank_transfer_input_is_validated(self):
        inv = self.new_invoice()
        bad = [dict(amount='0'), dict(amount='-5'), dict(amount='abc'), dict(amount=str(inv.total + 1)),
               dict(ref='12'), dict(ref='has spaces in it'), dict(ref=''),
               dict(paid_on=timezone.localdate() + timedelta(days=1)),
               dict(paid_on=self.issue_date(inv) - timedelta(days=1))]
        for kw in bad:
            with self.subTest(kw):
                amount, ref, paid_on = kw.get('amount', '100'), kw.get('ref', 'UTR000000777'), kw.get('paid_on')
                r = self.pay_bank(inv, amount, ref, paid_on=paid_on)
                self.assertEqual(r.status_code, 400, (kw, r.content))
        self.assertEqual(Payment.objects.count(), 0)

    def test_the_same_bank_reference_cannot_be_claimed_twice(self):
        a, b = self.new_invoice(), self.new_invoice(self.c2)
        self.assertEqual(self.pay_bank(a, 100, 'UTR-SAME-001').status_code, 200)
        self.assertEqual(self.pay_bank(a, 100, 'utr-same-001').status_code, 400)       # not even in another case
        self.assertEqual(self.pay_bank(b, 100, 'UTR-SAME-001').status_code, 400)       # nor by another customer on another invoice

    def test_you_cannot_claim_more_than_is_left_including_claims_already_waiting(self):
        inv = self.new_invoice()
        self.assertEqual(self.pay_bank(inv, inv.total - 50, 'UTR-BIG-0001').status_code, 200)
        r = self.pay_bank(inv, 100, 'UTR-BIG-0002')
        self.assertEqual(r.status_code, 400)
        self.assertIn('waiting for verification', json.dumps(r.json()))
        self.assertEqual(self.pay_bank(inv, 50, 'UTR-BIG-0003').status_code, 200)

    def test_only_the_customer_who_owns_the_invoice_can_report_a_payment(self):
        inv = self.new_invoice()
        self.assertEqual(self.pay_bank(inv, 100, 'UTR-OTHER-01', user=self.c2).status_code, 404)
        self.assertEqual(self.pay_bank(inv, 100, 'UTR-OTHER-02', user=self.admin).status_code, 403)
        self.assertEqual(Payment.objects.count(), 0)

    def test_administrator_verifies_and_the_invoice_is_updated(self):
        inv = self.new_invoice()
        adv = inv.installments.first().amount
        self.pay_bank(inv, adv)
        pid = Payment.objects.get().pk
        r = self.admin_post(f'/api/payments/{pid}/verify/', {'note': 'Seen in the HDFC statement'})
        self.assertEqual(r.status_code, 200, r.content)
        p = r.json()
        self.assertEqual((p['status'], D(p['verified_amount'])), ('verified', adv))
        self.assertRegex(p['receipt_number'], r'^REC-\d{4}-\d{5}$')
        inv.refresh_from_db()
        a, b = inv.installments.all()
        self.assertEqual((inv.status, inv.amount_paid, a.state, b.state), ('partially_paid', adv, 'paid', 'unpaid'))
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_verified').count(), 1)
        self.assertEqual(self.admin_post(f'/api/payments/{pid}/verify/').status_code, 400)           # not twice
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_verified').count(), 1)

    def test_paying_everything_closes_the_invoice(self):
        inv = self.new_invoice()
        self.pay_bank(inv, inv.total)
        self.admin_post(f'/api/payments/{Payment.objects.get().pk}/verify/')
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.balance_due, inv.dispatch_allowed), ('paid', 0, True))
        self.assertEqual(self.pay_bank(inv, 10, 'UTR-AFTER-001').status_code, 400)                  # nothing left to pay

    def test_the_administrator_records_what_really_arrived(self):
        inv = self.new_invoice()
        self.pay_bank(inv, 5000)
        pid = Payment.objects.get().pk
        self.assertEqual(self.admin_post(f'/api/payments/{pid}/verify/', {'received_amount': str(inv.total + 1)}).status_code, 400)
        r = self.admin_post(f'/api/payments/{pid}/verify/', {'received_amount': '4900', 'note': 'Bank charges deducted'})
        self.assertEqual((D(r.json()['claimed_amount']), D(r.json()['verified_amount'])), (D('5000'), D('4900')))
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, D('4900'))                                                # the received amount counts, not the claim

    def test_only_administrators_decide_on_payments(self):
        inv = self.new_invoice()
        self.pay_bank(inv, 100)
        pid = Payment.objects.get().pk
        for user in (self.c1, self.c2):
            self.assertIn(self.admin_post(f'/api/payments/{pid}/verify/', user=user).status_code, (403, 404))
            self.assertIn(self.admin_post(f'/api/payments/{pid}/reject/', {'category': 'other', 'reason': 'I want it rejected'}, user=user).status_code, (403, 404))
        self.assertEqual(Payment.objects.get().status, 'pending_verification')

    def test_rejection_needs_a_reason_and_the_customer_can_try_again(self):
        inv = self.new_invoice()
        self.pay_bank(inv, 1000, 'UTR-TYPO-0001')
        pid = Payment.objects.get().pk
        for body in ({'category': 'other'}, {'category': 'other', 'reason': 'short'}, {'category': 'zzz', 'reason': 'x' * 20}):
            self.assertEqual(self.admin_post(f'/api/payments/{pid}/reject/', body).status_code, 400)
        r = self.admin_post(f'/api/payments/{pid}/reject/', {'category': 'invalid_reference', 'reason': 'That reference is not in our statement.'})
        self.assertEqual((r.status_code, r.json()['status']), (200, 'rejected'))
        n = Notification.objects.get(user=self.c1, kind='payment_rejected')
        self.assertIn('not in our statement', n.message)
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, 0)
        self.assertEqual(self.pay_bank(inv, 1000, 'UTR-TYPO-0001').status_code, 200)               # a corrected resubmission is fine
        self.assertEqual(self.admin_post(f'/api/payments/{pid}/verify/').status_code, 400)         # but the rejected one stays rejected

    # ---------------------------------------------------------------- online payment and the signed gateway message
    def test_online_payment_amount_is_chosen_by_the_server(self):
        inv = self.new_invoice()
        r = self.start_online(inv)
        self.assertEqual(r.status_code, 201, r.content)
        p = r.json()
        self.assertEqual((p['status'], p['method'], D(p['claimed_amount'])), ('initiated', 'online', inv.total))
        self.assertTrue(p['gateway_order_id'].startswith('order_'))

    @override_settings(PAYMENT_ONLINE_MAX=1000)
    def test_large_amounts_are_kept_off_the_online_route(self):
        inv = self.new_invoice()
        self.assertEqual(self.start_online(inv, 1500).status_code, 400)
        self.assertEqual(D(self.start_online(inv).json()['claimed_amount']), D('1000.00'))        # default is the most it allows
        self.assertEqual(self.start_online(inv, inv.total + 1).status_code, 400)

    def test_a_successful_online_payment_is_credited_only_through_a_signed_message(self):
        inv = self.new_invoice()
        pid = self.start_online(inv).json()['id']
        self.client.force_authenticate(inv.customer)
        r = self.client.post(f'/api/payments/{pid}/simulate-gateway/', {'outcome': 'success'}, format='json')
        self.assertEqual((r.status_code, r.json()['status']), (200, 'verified'), r.content)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.amount_paid), ('paid', inv.total))
        p = Payment.objects.get(pk=pid)
        self.assertTrue(p.reference.startswith('pay_') and p.receipt_number.startswith('REC-'))
        self.assertEqual(PaymentEvent.objects.get().result, 'captured')

    def test_a_declined_card_gives_the_reason(self):
        inv = self.new_invoice()
        pid = self.start_online(inv).json()['id']
        self.client.force_authenticate(inv.customer)
        r = self.client.post(f'/api/payments/{pid}/simulate-gateway/', {'outcome': 'failure', 'reason': 'insufficient_funds'}, format='json')
        self.assertEqual(r.json()['status'], 'failed')
        self.assertIn('insufficient funds', r.json()['rejection_reason'])
        pid2 = self.start_online(inv).json()['id']
        self.assertEqual(self.client.post(f'/api/payments/{pid2}/simulate-gateway/', {'outcome': 'failure', 'reason': 'made-up'}, format='json').status_code, 400)

    def test_a_failed_online_payment_credits_nothing(self):
        inv = self.new_invoice()
        pid = self.start_online(inv).json()['id']
        self.client.force_authenticate(inv.customer)
        r = self.client.post(f'/api/payments/{pid}/simulate-gateway/', {'outcome': 'failure'}, format='json')
        self.assertEqual(r.json()['status'], 'failed')
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.amount_paid), ('issued', 0))
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_failed').count(), 1)
        self.assertEqual(self.client.post(f'/api/payments/{pid}/simulate-gateway/', {'outcome': 'success'}, format='json').status_code, 400)   # finished

    def test_a_new_online_attempt_replaces_the_old_one(self):
        inv = self.new_invoice()
        first = self.start_online(inv).json()['id']
        second = self.start_online(inv).json()['id']
        self.assertEqual(Payment.objects.get(pk=first).status, 'failed')
        self.assertEqual(Payment.objects.get(pk=second).status, 'initiated')

    def test_a_message_with_a_bad_signature_is_refused(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        body, sig = self.signed(self.event_for(p))
        for bad_sig in ('', 'deadbeef', sig[:-1] + ('0' if sig[-1] != '0' else '1')):
            r = self.send(body, bad_sig)
            self.assertEqual((r.status_code, r.json()['result']), (400, 'bad_signature'))
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, 0)
        self.assertEqual(Payment.objects.get(pk=p.pk).status, 'initiated')

    def test_a_tampered_message_is_refused(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        genuine = self.event_for(p, amount='1.00')
        forged = dict(genuine, amount=str(p.claimed_amount))                         # signed for 1 rupee, edited to look bigger
        body, sig = self.signed(forged, key_event=genuine)
        self.assertEqual(self.send(body, sig).status_code, 400)
        self.assertEqual(Payment.objects.get(pk=p.pk).status, 'initiated')

    def test_a_customer_cannot_credit_themselves_by_calling_the_webhook(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        self.client.force_authenticate(inv.customer)                                # being logged in proves nothing here
        body = json.dumps(self.event_for(p), sort_keys=True).encode()
        r = self.client.generic('POST', WEBHOOK, body, content_type='application/json', HTTP_X_PAYMENT_SIGNATURE='anything')
        self.assertEqual(r.status_code, 400)
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, 0)

    def test_a_repeated_message_is_ignored_not_paid_twice(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        body, sig = self.signed(self.event_for(p, event_id='evt_once'))
        self.assertEqual(self.send(body, sig).json()['result'], 'captured')
        self.assertEqual(self.send(body, sig).json()['result'], 'duplicate')
        self.assertEqual(self.send(body, sig).json()['result'], 'duplicate')
        inv.refresh_from_db()
        self.assertEqual(inv.amount_paid, inv.total)
        self.assertEqual(Payment.objects.filter(status='verified').count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_verified').count(), 1)

    def test_a_correctly_signed_message_with_the_wrong_amount_is_not_credited(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        body, sig = self.signed(self.event_for(p, amount='1.00'))
        self.assertEqual(self.send(body, sig).json()['result'], 'amount_mismatch')
        inv.refresh_from_db()
        p.refresh_from_db()
        self.assertEqual((inv.amount_paid, p.status), (0, 'failed'))
        self.assertEqual(Notification.objects.filter(kind='payment_mismatch').count(), 2)          # both admins are told

    def test_unknown_malformed_and_unsupported_messages_change_nothing(self):
        inv = self.new_invoice()
        p = Payment.objects.get(pk=self.start_online(inv).json()['id'])
        body, sig = self.signed(dict(self.event_for(p), order_id='order_does_not_exist'))
        self.assertEqual(self.send(body, sig).json()['result'], 'unknown_order')
        body = b'{not json'
        self.assertEqual(self.send(body, get_gateway().sign(body)).status_code, 400)
        body, sig = self.signed({'type': 'payment.captured'})                         # signed but missing fields
        self.assertEqual(self.send(body, sig).status_code, 400)
        body, sig = self.signed(self.event_for(p, kind='refund.created', event_id='evt_x'))
        self.assertEqual(self.send(body, sig).json()['result'], 'ignored_type')
        self.assertEqual(Payment.objects.get(pk=p.pk).status, 'initiated')

    @override_settings(DEBUG=False, ALLOW_SIMULATED_PAYMENTS=False, PAYMENT_GATEWAY='simulated')
    def test_the_demo_gateway_cannot_run_in_production_by_accident(self):
        self.assertIsNone(get_gateway())
        inv = self.new_invoice()
        self.assertEqual(self.start_online(inv).status_code, 400)
        self.assertEqual(self.send(b'{}', 'x').status_code, 404)

    @override_settings(DEBUG=True, ALLOW_SIMULATED_PAYMENTS=False, PAYMENT_GATEWAY='simulated')
    def test_the_demo_gateway_runs_in_development(self):
        self.assertEqual(get_gateway().name, 'simulated')

    def test_the_webhook_only_accepts_post(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(WEBHOOK).status_code, 405)

    @override_settings(PAYMENT_GATEWAY='disabled')
    def test_with_the_gateway_off_online_payment_and_the_demo_are_unavailable(self):
        inv = self.new_invoice()
        self.assertEqual(self.start_online(inv).status_code, 400)
        body = b'{}'
        self.assertEqual(self.send(body, 'x').status_code, 404)
        self.client.force_authenticate(inv.customer)
        self.assertEqual(self.client.get(f'/api/invoices/{inv.pk}/').json()['online']['enabled'], False)
        self.assertEqual(self.pay_bank(inv, 100, 'UTR-OFFLINE01').status_code, 200)              # bank transfer still works

    # ---------------------------------------------------------------- goods do not leave unpaid
    def to_clearance(self, shipment):
        for m in shipment.milestones.filter(actual_at__isnull=True).order_by('sequence'):
            if m.code == 'dispatch_clearance':
                return m
            update_milestone(shipment.pk, m.pk, self.admin, 'complete')

    def clear(self, shipment, m):
        self.client.force_authenticate(self.admin)
        return self.client.post(f'/api/shipments/{shipment.pk}/milestones/{m.pk}/update/', {'action': 'complete'}, format='json')

    def test_dispatch_clearance_is_blocked_until_the_invoice_is_paid(self):
        inv = self.new_invoice()
        m = self.to_clearance(inv.shipment)
        r = self.clear(inv.shipment, m)
        self.assertEqual(r.status_code, 400)
        self.assertIn('Payment is required before dispatch', r.json()['detail'])
        self.assertIn(inv.number, r.json()['detail'])
        m.refresh_from_db()
        self.assertIsNone(m.actual_at)
        # half paid is still blocked
        self.pay_bank(inv, inv.installments.first().amount, 'UTR-HALF-0001')
        self.admin_post(f'/api/payments/{Payment.objects.get().pk}/verify/')
        self.assertEqual(self.clear(inv.shipment, m).status_code, 400)
        # a reported but unverified payment does not unblock it either
        inv.refresh_from_db()
        self.pay_bank(inv, inv.balance_due, 'UTR-HALF-0002')
        self.assertEqual(self.clear(inv.shipment, m).status_code, 400)
        # verified in full: now it goes
        self.admin_post(f"/api/payments/{Payment.objects.get(reference='UTR-HALF-0002').pk}/verify/")
        self.assertEqual(self.clear(inv.shipment, m).status_code, 200)

    def test_steps_before_clearance_do_not_need_payment(self):
        inv = self.new_invoice()
        self.assertIsNotNone(self.to_clearance(inv.shipment))                      # reached without any payment

    def test_an_administrator_can_allow_dispatch_but_it_is_recorded(self):
        inv = self.new_invoice()
        m = self.to_clearance(inv.shipment)
        for body in ({}, {'reason': 'short'}):
            self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/allow-dispatch/', body).status_code, 400)
        self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/allow-dispatch/', {'reason': 'Trusted account, pays at month end.'}, user=self.c1).status_code, 403)
        r = self.admin_post(f'/api/invoices/{inv.pk}/allow-dispatch/', {'reason': 'Trusted account, pays at month end.'})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((d['dispatch_allowed'], d['dispatch_override_by_name']), (True, 'boss'))
        self.assertIn('month end', d['dispatch_override_reason'])
        self.assertEqual(d['status'], 'issued')                                    # the money is still owed
        self.assertEqual(self.clear(inv.shipment, m).status_code, 200)

    def test_an_override_on_a_paid_invoice_makes_no_sense(self):
        inv = self.new_invoice()
        settle_invoice(inv, self.admin)
        self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/allow-dispatch/', {'reason': 'Not needed at all.'}).status_code, 400)

    def test_older_shipments_without_an_invoice_are_never_blocked(self):
        s = Shipment.objects.create(customer=self.c1, origin='A', destination='B', weight_kg=1, estimated_cost=1)
        from .serializers import ShipmentSerializer
        from .tracking_services import build_tracking
        build_tracking(s, transit_hours=24)
        m = self.to_clearance(s)
        self.assertEqual(self.clear(s, m).status_code, 200)

    # ---------------------------------------------------------------- refunds
    def test_refunds_are_limited_to_what_was_paid_and_reopen_the_balance(self):
        inv = self.new_invoice()
        settle_invoice(inv, self.admin)
        inv.refresh_from_db()
        self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/refund/', {'amount': str(inv.total + 1), 'reason': 'More than was paid'}).status_code, 400)
        self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/refund/', {'amount': '100', 'reason': 'short'}).status_code, 400)
        self.assertEqual(self.admin_post(f'/api/invoices/{inv.pk}/refund/', {'amount': '100', 'reason': 'Customer cancelled part of the load'}, user=self.c1).status_code, 403)
        r = self.admin_post(f'/api/invoices/{inv.pk}/refund/', {'amount': '100', 'reason': 'Customer cancelled part of the load'})
        self.assertEqual(r.status_code, 200, r.content)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.amount_paid, inv.balance_due, inv.dispatch_allowed), ('partially_paid', inv.total - 100, D('100.00'), False))
        refund = Payment.objects.get(kind='refund')
        self.assertTrue(refund.receipt_number.startswith('RFN-'))
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_refunded').count(), 1)

    # ---------------------------------------------------------------- reminders and summaries
    def test_an_overdue_instalment_is_flagged_once(self):
        inv = self.new_invoice()
        PaymentInstallment.objects.filter(invoice=inv, sequence=1).update(due_at=timezone.now() - timedelta(hours=3))
        self.assertTrue(Invoice.objects.get(pk=inv.pk).is_overdue)
        self.assertEqual(check_payments_due(), 1)
        self.assertEqual(check_payments_due(), 0)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_overdue').count(), 1)
        self.assertEqual(Notification.objects.filter(kind='payment_overdue', user__role='admin').count(), 2)

    def test_an_instalment_due_soon_gets_one_reminder_and_a_paid_one_none(self):
        inv = self.new_invoice()
        PaymentInstallment.objects.filter(invoice=inv, sequence=1).update(due_at=timezone.now() + timedelta(hours=5))
        check_payments_due()
        check_payments_due()
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='payment_due_soon').count(), 1)
        settle_invoice(inv, self.admin)
        PaymentInstallment.objects.filter(invoice=inv).update(due_at=timezone.now() - timedelta(days=1))
        self.assertEqual(check_payments_due(), 0)

    def test_summaries_for_both_roles(self):
        inv = self.new_invoice()
        PaymentInstallment.objects.filter(invoice=inv, sequence=1).update(due_at=timezone.now() - timedelta(hours=3))
        self.pay_bank(inv, 100, 'UTR-SUM-00001')
        self.client.force_authenticate(self.c1)
        s = self.client.get('/api/invoices/summary/').json()
        self.assertEqual((s['due'], s['overdue']), (1, 1))
        self.assertAlmostEqual(s['outstanding'], float(inv.total), places=1)
        self.client.force_authenticate(self.admin)
        a = self.client.get('/api/invoices/summary/').json()
        self.assertEqual((a['to_verify'], a['overdue'], a['open_invoices']), (1, 1, 1))
        self.assertEqual(len(self.client.get('/api/invoices/?overdue=1').json()), 1)
        self.assertEqual(len(self.client.get('/api/payments/?status=pending_verification').json()), 1)
        self.assertEqual(self.client.get('/api/payments/?status=verified').json(), [])

    def test_the_ledger_matches_the_payment_records(self):
        inv = self.new_invoice()
        for i, amt in enumerate((1000, 2500, 400)):
            self.pay_bank(inv, amt, f'UTR-LEDGER-{i:03d}')
        for p in Payment.objects.all():
            self.admin_post(f'/api/payments/{p.pk}/verify/')
        self.admin_post(f'/api/invoices/{inv.pk}/refund/', {'amount': '300', 'reason': 'Rate corrected after approval'})
        inv.refresh_from_db()
        verified = sum(p.verified_amount for p in Payment.objects.filter(kind='payment', status='verified'))
        refunded = sum(p.verified_amount for p in Payment.objects.filter(kind='refund'))
        self.assertEqual(inv.amount_paid, verified - refunded)
        self.assertEqual(sum(i.paid_amount for i in inv.installments.all()), inv.amount_paid)
