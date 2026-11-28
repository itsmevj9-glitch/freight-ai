"""One complete life of a shipment, using real login tokens and only the public API:
register, compare, request, approval, tracking, a delay, delivery, and support chat."""
from datetime import timedelta
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone

from .ml.predictor import MODEL_PATH
from .models import Notification
from .testing import BaseAPITestCase

User = get_user_model()
PW = 'Str0ng!Pass99'


class FullJourneyTests(BaseAPITestCase):
    def login(self, username):
        self.client.credentials()
        r = self.client.post('/api/login/', {'username': username, 'password': PW}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()['access']

    def as_(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

    def test_booking_to_delivery_with_a_delay_and_a_chat(self):
        call_command('seed_catalog', verbosity=0)
        User.objects.create_user('boss', 'boss@x.com', PW, role='admin')

        # 1. a new customer registers and logs in
        self.client.credentials()
        r = self.client.post('/api/register/', {'username': 'priya', 'email': 'priya@x.com', 'password': PW}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        cust, admin = self.login('priya'), self.login('boss')
        self.as_(cust)
        self.assertEqual(self.client.get('/api/me/').json()['role'], 'customer')

        # 2. she picks goods and compares services
        cats = {c['slug']: c for c in self.client.get('/api/cargo-categories/').json()}
        grain = cats['agri-grains']
        self.assertTrue(grain['quantity_help'] and grain['handling_options'])
        self.assertIn('Chennai', self.client.get('/api/routes/network/').json()['network']['Kochi'])
        day = (timezone.localdate() + timedelta(days=3)).isoformat()
        found = self.client.get('/api/routes/search/', {'origin': 'Kochi', 'destination': 'Chennai', 'cargo_category': grain['id'],
                                                         'weight_kg': 8000, 'dispatch_date': day}).json()
        options = [o for o in found['options'] if o['suitable']]
        self.assertEqual(len(options), 2)
        fastest = min(options, key=lambda o: o['transit_hours'])

        # 3. she submits a request: pending, and there is nothing to track yet
        r = self.client.post('/api/bookings/', dict(cargo_category=grain['id'], cargo_description='Basmati rice, 50 kg bags',
                             quantity=160, total_weight_kg='8000', route=fastest['id'], preferred_dispatch_date=day,
                             special_handling=['Keep dry (covered wagon)']), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        booking = r.json()
        self.assertEqual(booking['status'], 'pending')
        self.assertEqual(self.client.get('/api/shipments/').json(), [])
        self.assertEqual(self.client.get('/api/dashboard/').json()['stats']['total'], 0)
        self.assertEqual(self.client.post(f"/api/bookings/{booking['id']}/approve/").status_code, 403)     # she cannot approve herself

        # 4. the administrator reviews and approves
        self.as_(admin)
        self.assertEqual(self.client.get('/api/bookings/summary/').json()['counts']['pending'], 1)
        detail = self.client.get(f"/api/bookings/{booking['id']}/").json()
        self.assertIn(detail['capacity']['status'], ('available', 'limited'))
        r = self.client.post(f"/api/bookings/{booking['id']}/approve/", {'message': 'Please bring the goods to the terminal by 6 am.'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        sid = r.json()['shipment_pk']

        # 5. she now sees an approved booking and a tracked shipment
        self.as_(cust)
        self.assertEqual(self.client.get(f"/api/bookings/{booking['id']}/").json()['status'], 'approved')
        ship = self.client.get(f'/api/shipments/{sid}/').json()
        self.assertGreaterEqual(len(ship['milestones']), 8)
        self.assertEqual([m['state'] for m in ship['milestones'][:3]], ['completed', 'completed', 'upcoming'])
        self.assertTrue(ship['eta']['scheduled'])

        # 5b. she sees the invoice; dispatch is blocked until it is paid
        invoice = self.client.get('/api/invoices/').json()[0]
        self.assertEqual((invoice['status'], len(invoice['installments'])), ('issued', 2))
        self.assertEqual(ship['payment']['dispatch_allowed'], False)
        self.as_(admin)
        steps = self.client.get(f'/api/shipments/{sid}/').json()['milestones']
        while True:                                                  # complete the steps before dispatch clearance
            nxt = next(m for m in self.client.get(f'/api/shipments/{sid}/').json()['milestones'] if m['state'] != 'completed')
            r = self.client.post(f"/api/shipments/{sid}/milestones/{nxt['id']}/update/", {'action': 'complete'}, format='json')
            if nxt['code'] == 'dispatch_clearance':
                self.assertEqual(r.status_code, 400)
                self.assertIn('Payment is required before dispatch', r.json()['detail'])
                break
            self.assertEqual(r.status_code, 200, r.content)
        # she pays by bank transfer and reports it; the administrator verifies it
        self.as_(cust)
        r = self.client.post(f"/api/invoices/{invoice['id']}/pay-bank/", {'amount': invoice['total'], 'reference': 'HDFC24112600123',
                                                                          'paid_on': timezone.localdate().isoformat()}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'issued')                # reported money does not count until verified
        self.as_(admin)
        pid = next(p['id'] for p in self.client.get('/api/payments/?status=pending_verification').json())
        r = self.client.post(f'/api/payments/{pid}/verify/', {}, format='json')
        self.assertEqual((r.status_code, r.json()['status']), (200, 'verified'), r.content)
        self.assertEqual(self.client.get(f"/api/invoices/{invoice['id']}/").json()['status'], 'paid')

        # 6. the operations team moves it forward with messages, reports a delay, resolves it
        self.as_(admin)

        def advance_to(code):
            while True:
                m = self.client.get(f'/api/shipments/{sid}/').json()
                nxt = next(x for x in m['milestones'] if x['state'] != 'completed')
                r = self.client.post(f"/api/shipments/{sid}/milestones/{nxt['id']}/update/",
                                     {'action': 'complete', 'message': f"{nxt['title']} done.", 'location': 'Kochi terminal'}, format='json')
                self.assertEqual(r.status_code, 200, r.content)
                if nxt['code'] == code:
                    return r.json()
        self.assertEqual(advance_to('dispatched')['status'], 'dispatched')
        r = self.client.post(f'/api/shipments/{sid}/exceptions/', {'category': 'weather', 'description': 'Heavy rain closed the line near Salem.',
                                                                     'delay_hours': 6}, format='json')
        self.assertEqual(r.status_code, 200)
        exc = r.json()['exceptions'][0]
        self.assertTrue(r.json()['eta']['estimate_revised'])
        self.assertEqual(self.client.post(f"/api/shipments/{sid}/exceptions/{exc['id']}/resolve/", {'note': 'Line reopened.'}, format='json').status_code, 200)

        # 7. the customer sees the delay, the revised arrival and the messages
        self.as_(cust)
        ship = self.client.get(f'/api/shipments/{sid}/').json()
        self.assertEqual((ship['status'], ship['eta']['estimate_revised']), ('dispatched', True))
        self.assertTrue(any('Heavy rain' in u['message'] for u in ship['updates']))
        self.assertTrue(ship['exceptions'][0]['is_resolved'])

        # 8. she asks about it, support answers, the thread is closed
        r = self.client.post('/api/conversations/', {'topic': 'delay', 'shipment': sid, 'message': 'Will it still arrive on Friday?'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        cid = r.json()['id']
        self.as_(admin)
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 1)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/messages/', {'body': 'The revised arrival time is on your tracking page.'}, format='json').status_code, 201)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/resolve/').json()['status'], 'resolved')
        self.as_(cust)
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 1)

        # 9. delivery
        self.as_(admin)
        done = advance_to('delivered')
        self.assertEqual(done['status'], 'delivered')
        self.as_(cust)
        ship = self.client.get(f'/api/shipments/{sid}/').json()
        self.assertIsNone(ship['prediction'])
        self.assertIsNotNone(ship['eta']['actual'])
        self.assertTrue(all(m['state'] == 'completed' for m in ship['milestones']))
        stats = self.client.get('/api/dashboard/').json()['stats']
        self.assertEqual((stats['total'], stats['completed'], stats['active']), (1, 1, 0))

        # 10. the alerts she received, each exactly once and in her own list
        kinds = [n['kind'] for n in self.client.get('/api/notifications/').json()]
        for k in ('booking_submitted', 'booking_approved', 'invoice_issued', 'payment_submitted', 'payment_verified', 'shipment_dispatched',
                  'milestone_completed', 'shipment_delayed', 'eta_changed', 'shipment_delivered', 'admin_reply'):
            self.assertIn(k, kinds, k)
        for k in ('booking_submitted', 'booking_approved', 'invoice_issued', 'payment_verified', 'shipment_dispatched', 'shipment_delayed', 'eta_changed', 'shipment_delivered'):
            self.assertEqual(kinds.count(k), 1, f'{k} was sent more than once')
        self.assertFalse(Notification.objects.filter(user__username='priya', kind='new_message').exists())     # admin-only alert

    @skipUnless(MODEL_PATH.exists(), 'train the model first')
    def test_prediction_appears_after_approval_and_reacts_to_a_delay(self):
        call_command('seed_catalog', verbosity=0)
        User.objects.create_user('boss', 'boss@x.com', PW, role='admin')
        User.objects.create_user('ravi', 'ravi@x.com', PW)
        cust, admin = self.login('ravi'), self.login('boss')
        self.as_(cust)
        cat = next(c for c in self.client.get('/api/cargo-categories/').json() if c['slug'] == 'perishable')
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        route = next(o for o in self.client.get('/api/routes/search/', {'origin': 'Kochi', 'destination': 'Mumbai', 'cargo_category': cat['id'],
                                                                         'weight_kg': 4000, 'dispatch_date': day}).json()['options'] if o['suitable'])
        bid = self.client.post('/api/bookings/', dict(cargo_category=cat['id'], cargo_description='Fresh fish', quantity=40, total_weight_kg='4000',
                                                       route=route['id'], preferred_dispatch_date=day), format='json').json()['id']
        self.as_(admin)
        with self.captureOnCommitCallbacks(execute=True):
            sid = self.client.post(f'/api/bookings/{bid}/approve/', {}, format='json').json()['shipment_pk']
        self.as_(cust)
        p1 = self.client.get(f'/api/shipments/{sid}/').json()['prediction']
        self.assertIsNotNone(p1['predicted_delay_hours'])
        self.as_(admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/api/shipments/{sid}/exceptions/', {'category': 'delay', 'description': 'Yard congestion at the origin.', 'delay_hours': 14}, format='json')
        self.as_(cust)
        p2 = self.client.get(f'/api/shipments/{sid}/').json()['prediction']
        self.assertGreaterEqual(p2['lag_hours'], 13.9)
        self.assertGreater(p2['delay_probability'], p1['delay_probability'] - 0.001)
