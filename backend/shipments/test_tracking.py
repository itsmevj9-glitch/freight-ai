from datetime import datetime, timedelta
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from .testing import BaseAPITestCase as APITestCase, settle_invoice

from .ml.predictor import MODEL_PATH
from .models import (BookingRequest, CargoCategory, Milestone, Notification, Prediction, RouteOption,
                     Shipment, TrackingUpdate)
from .services import check_overdue

User = get_user_model()


class TrackingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        cls.c1 = User.objects.create_user('c1', 'c1@x.com', 'Pass12345!')
        cls.c2 = User.objects.create_user('c2', 'c2@x.com', 'Pass12345!')
        cls.admin = User.objects.create_user('boss', 'b@x.com', 'Pass12345!', role='admin')
        cls.day = (timezone.localdate() + timedelta(days=3)).isoformat()

    def shipment(self, service='express', cat='agri-grains', origin='Kochi', dest='Chennai', handling=(), paid=True):
        route = RouteOption.objects.get(origin=origin, destination=dest, service_type=service)
        self.client.force_authenticate(self.c1)
        r = self.client.post('/api/bookings/', dict(
            cargo_category=CargoCategory.objects.get(slug=cat).pk, cargo_description='Test goods', quantity=10,
            total_weight_kg='5000', route=route.pk, preferred_dispatch_date=self.day,
            special_handling=list(handling)), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.client.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):          # runs the prediction refresh, as production does
            r = self.client.post(f"/api/bookings/{r.json()['id']}/approve/", {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        s = Shipment.objects.get(pk=r.json()['shipment_pk'])
        if paid:                                                     # goods do not leave unpaid, so most tests settle the bill first
            settle_invoice(s.invoice, self.admin)
        return s

    def act(self, s, m, action, user=None, **data):
        self.client.force_authenticate(user or self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f'/api/shipments/{s.pk}/milestones/{m.pk}/update/', dict(action=action, **data), format='json')

    def nxt(self, s):
        return s.milestones.filter(actual_at__isnull=True).order_by('sequence').first()

    def advance_to(self, s, code):
        while True:
            m = self.nxt(s)
            self.assertEqual(self.act(s, m, 'complete').status_code, 200)
            if m.code == code:
                return m

    def titles(self, s):
        return [m.title for m in s.milestones.all()]

    # ---- the timeline depends on the route and the cargo
    def test_milestones_depend_on_route_and_cargo(self):
        express = self.shipment('express')
        standard = self.shipment('standard')
        chem = self.shipment('standard', 'chemicals')
        pickup = self.shipment('express', 'containers', handling=['Port or inland depot pickup needed'])
        self.assertIn('Passed through Coimbatore terminal', self.titles(express))
        self.assertIn('Passed through Salem terminal', self.titles(standard))
        self.assertNotIn('Cargo inspection completed', self.titles(standard))
        self.assertIn('Cargo inspection completed', self.titles(chem))
        self.assertNotIn('Cargo collection scheduled', self.titles(express))
        self.assertIn('Cargo collection scheduled', self.titles(pickup))
        base = len(self.titles(express))
        self.assertEqual((len(self.titles(chem)), len(self.titles(pickup))), (base + 1, base + 1))   # one extra step each
        direct = self.shipment('express', 'agri-grains', 'Mumbai', 'Pune')
        self.assertFalse(any(t.startswith('Passed through') for t in self.titles(direct)))           # no stops on a direct route
        self.assertEqual(len(self.titles(direct)), base - 2)
        for gone in ('Loading started', 'Departed from origin terminal', 'Unloading started', 'Unloading completed',
                     'Customer collection or final delivery in progress', 'Transshipment completed at Salem'):
            for ship in (express, standard, chem, pickup, direct):
                self.assertNotIn(gone, self.titles(ship))                                            # the shortened steps stay gone

    def test_a_typical_journey_is_short(self):
        s = self.shipment('express')
        self.assertEqual(len(self.titles(s)), 10)                                                    # 2 automatic + 8 for the administrator
        self.assertEqual([m.code for m in s.milestones.all()], ['booking_confirmed', 'allocation_completed', 'received_origin', 'loaded',
                                                                'dispatch_clearance', 'dispatched', 'passed_coimbatore', 'passed_salem',
                                                                'arrived_destination', 'delivered'])

    def test_timeline_is_ordered_and_lands_on_the_planned_time(self):
        s = self.shipment('standard')
        ms = list(s.milestones.all())
        times = [m.expected_at for m in ms]
        self.assertEqual(times, sorted(times))
        self.assertEqual([m.code for m in ms[:2]], ['booking_confirmed', 'allocation_completed'])
        self.assertTrue(all(m.actual_at for m in ms[:2]) and not any(m.actual_at for m in ms[2:]))
        dispatched = next(m for m in ms if m.code == 'dispatched')
        self.assertAlmostEqual((ms[-1].expected_at - dispatched.expected_at).total_seconds() / 3600,
                               s.planned_transit_hours, delta=0.1)
        self.assertEqual((ms[-1].code, ms[-1].name, s.status), ('delivered', 'delivered', 'booked'))
        self.assertFalse(s.is_overdue)
        self.assertEqual(TrackingUpdate.objects.filter(shipment=s).count(), 2)

    def test_tracking_exists_only_through_approval(self):
        self.client.force_authenticate(self.c1)
        self.client.post('/api/bookings/', dict(
            cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice', quantity=1,
            total_weight_kg='1000', route=RouteOption.objects.get(origin='Kochi', destination='Chennai',
                                                                  service_type='express').pk,
            preferred_dispatch_date=self.day), format='json')
        self.assertEqual(Shipment.objects.count(), 0)
        self.assertEqual(self.client.get('/api/shipments/').json(), [])

    # ---- administrator updates
    def test_customers_cannot_change_official_records(self):
        s = self.shipment()
        m = self.nxt(s)
        for user in (self.c1, self.c2):
            self.assertIn(self.act(s, m, 'complete', user=user).status_code, (403, 404))
        self.client.force_authenticate(self.c1)
        r = self.client.post(f'/api/shipments/{s.pk}/exceptions/', {'category': 'delay', 'description': 'x' * 20,
                                                                    'delay_hours': 5}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertIsNone(self.nxt(s).actual_at)

    def test_steps_must_be_done_in_order_and_only_once(self):
        s = self.shipment()
        ms = list(s.milestones.all())
        third = ms[3]
        self.assertEqual(self.act(s, third, 'complete').status_code, 400)
        self.assertEqual(self.act(s, ms[2], 'start').status_code, 200)
        self.assertEqual(self.act(s, ms[2], 'start').status_code, 400)
        self.assertEqual(self.act(s, ms[2], 'complete').status_code, 200)
        self.assertEqual(self.act(s, ms[2], 'complete').status_code, 400)
        self.assertEqual(self.act(s, ms[2], 'bogus').status_code, 400)

    def test_message_location_and_time_are_saved_and_visible_to_customer(self):
        s = self.shipment()
        m = self.nxt(s)
        when = timezone.now() - timedelta(seconds=30)
        r = self.act(s, m, 'complete', message='Cargo arrived and is being checked in.',
                     location='Kochi Vallarpadam terminal', occurred_at=when.isoformat())
        self.assertEqual(r.status_code, 200, r.content)
        m.refresh_from_db()
        self.assertEqual(m.location, 'Kochi Vallarpadam terminal')
        self.assertAlmostEqual(m.actual_at.timestamp(), when.timestamp(), delta=1)
        self.client.force_authenticate(self.c1)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        ms = next(x for x in d['milestones'] if x['id'] == m.pk)
        self.assertEqual(ms['state'], 'completed')
        self.assertEqual(ms['updates'][0]['message'], 'Cargo arrived and is being checked in.')
        self.assertEqual(ms['updates'][0]['created_by_name'], 'boss')
        self.assertTrue(any(u['message'].startswith('Cargo arrived') for u in d['updates']))

    def test_note_start_states(self):
        s = self.shipment()
        m = self.nxt(s)
        self.assertEqual(self.act(s, m, 'note').status_code, 400)                 # a note needs text
        self.assertEqual(self.act(s, m, 'note', message='Waiting for the wagon.').status_code, 200)
        self.act(s, m, 'start')
        self.client.force_authenticate(self.c1)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        self.assertEqual(next(x for x in d['milestones'] if x['id'] == m.pk)['state'], 'in_progress')
        self.assertEqual(sum(1 for x in d['milestones'] if x['state'] == 'upcoming'), len(d['milestones']) - 3)

    def test_bad_times_are_rejected(self):
        s = self.shipment()
        m = self.nxt(s)
        future = (timezone.now() + timedelta(hours=3)).isoformat()
        past = (timezone.now() - timedelta(days=5)).isoformat()
        self.assertEqual(self.act(s, m, 'complete', occurred_at=future).status_code, 400)
        self.assertEqual(self.act(s, m, 'complete', occurred_at=past).status_code, 400)
        self.assertEqual(s.milestones.filter(actual_at__isnull=False).count(), 2)     # nothing changed

    def test_status_follows_phases_and_notifies_once(self):
        s = self.shipment()
        self.advance_to(s, 'dispatch_clearance')
        s.refresh_from_db()
        self.assertEqual(s.status, 'booked')
        self.advance_to(s, 'dispatched')
        s.refresh_from_db()
        self.assertEqual(s.status, 'dispatched')
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='shipment_dispatched').count(), 1)
        self.advance_to(s, 'passed_coimbatore')
        s.refresh_from_db()
        self.assertEqual(s.status, 'in_transit')                                                     # in transit once it passes the first stop
        self.assertGreaterEqual(Notification.objects.filter(user=self.c1, kind='milestone_completed').count(), 3)

    def test_delivery_finishes_the_shipment(self):
        s = self.shipment('express', 'agri-grains', 'Mumbai', 'Pune')
        self.advance_to(s, 'delivered')
        s.refresh_from_db()
        self.assertEqual(s.status, 'delivered')
        self.assertIsNotNone(s.actual_arrival)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='shipment_delivered').count(), 1)
        self.client.force_authenticate(self.c1)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        self.assertIsNone(d['prediction'])
        self.assertIsNotNone(d['eta']['actual'])
        self.assertIsNotNone(d['eta']['actual_delay_hours'])

    # ---- delays and arrival estimates
    def test_delay_report_validation(self):
        s = self.shipment()
        url = f'/api/shipments/{s.pk}/exceptions/'
        self.client.force_authenticate(self.admin)
        bad = [dict(category='delay', description='short', delay_hours=3),
               dict(category='delay', description='Wagon fault at the yard.'),               # needs hours or an ETA
               dict(category='delay', description='Wagon fault at the yard.', delay_hours=0),
               dict(category='nonsense', description='Wagon fault at the yard.', delay_hours=3),
               dict(category='delay', description='Wagon fault at the yard.',
                    new_estimated_arrival=(timezone.now() - timedelta(days=1)).isoformat())]
        for body in bad:
            self.assertEqual(self.client.post(url, body, format='json').status_code, 400, body)
        self.assertEqual(OperationalException_count(s), 0)

    def test_delay_shifts_the_plan_and_keeps_the_original(self):
        s = self.shipment()
        before = {m.pk: m.expected_at for m in s.milestones.all()}
        sched = s.scheduled_arrival
        self.client.force_authenticate(self.admin)
        r = self.client.post(f'/api/shipments/{s.pk}/exceptions/', {
            'category': 'weather', 'description': 'Heavy rain has closed the line near Salem.', 'delay_hours': 6}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertTrue(d['eta']['estimate_revised'])
        iso = lambda v: datetime.fromisoformat(v.replace('Z', '+00:00'))
        gap = iso(d['eta']['latest_estimate']) - iso(d['eta']['scheduled'])
        self.assertAlmostEqual(gap.total_seconds() / 3600, 6, delta=0.01)
        for m in Shipment.objects.get(pk=s.pk).milestones.all():
            self.assertEqual(m.expected_at, before[m.pk])                       # the original plan is untouched
            if not m.actual_at:
                self.assertAlmostEqual((m.effective_expected - m.expected_at).total_seconds() / 3600, 6, delta=0.01)
        self.assertEqual(Shipment.objects.get(pk=s.pk).scheduled_arrival, sched)
        self.assertEqual(len(d['exceptions']), 1)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='shipment_delayed').count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='eta_changed').count(), 1)
        self.assertEqual(BookingRequest.objects.get(pk=s.booking_id).status, 'approved')      # approval is never rewritten
        # a second delay stacks on the latest estimate
        d2 = self.client.post(f'/api/shipments/{s.pk}/exceptions/', {
            'category': 'delay', 'description': 'Further wait for a replacement locomotive.', 'delay_hours': 2}, format='json').json()
        self.assertEqual(len(d2['exceptions']), 2)
        self.assertEqual(Shipment.objects.get(pk=s.pk).estimated_arrival - sched, timedelta(hours=8))

    def test_exception_can_be_resolved_once(self):
        s = self.shipment()
        self.client.force_authenticate(self.admin)
        eid = self.client.post(f'/api/shipments/{s.pk}/exceptions/', {
            'category': 'equipment', 'description': 'Hot axle detected, wagon being swapped.'}, format='json').json()['exceptions'][0]['id']
        url = f'/api/shipments/{s.pk}/exceptions/{eid}/resolve/'
        self.assertEqual(self.client.post(url, {'note': 'Wagon replaced.'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 400)
        self.client.force_authenticate(self.c2)
        self.assertEqual(self.client.get(f'/api/shipments/{s.pk}/').status_code, 404)

    # ---- alerts
    def test_overdue_alert_is_only_for_the_blocking_step_and_clears_after_a_reported_delay(self):
        s = self.shipment()
        Milestone.objects.filter(shipment=s, actual_at__isnull=True).update(expected_at=timezone.now() - timedelta(days=1))
        self.assertEqual(check_overdue(), 1)                           # one step blocks the journey, not all of them
        self.assertEqual(check_overdue(), 0)                           # and only once
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='milestone_overdue').count(), 1)
        self.client.force_authenticate(self.admin)
        self.client.post(f'/api/shipments/{s.pk}/exceptions/', {
            'category': 'delay', 'description': 'Operational hold at the terminal yard.',
            'new_estimated_arrival': (timezone.now() + timedelta(days=3)).isoformat()}, format='json')
        s = Shipment.objects.get(pk=s.pk)
        self.assertFalse(s.is_overdue)                                  # the revised plan is now the reference

    # ---- older shipments keep working
    def test_legacy_four_step_shipment_still_works(self):
        s = Shipment.objects.create(customer=self.c1, origin='Kochi', destination='Chennai', weight_kg=1000, estimated_cost=1)
        now = timezone.now()
        for i, name in enumerate(['booked', 'dispatched', 'in_transit', 'delivered'], start=1):
            Milestone.objects.create(shipment=s, name=name, sequence=i, expected_at=now + timedelta(hours=i * 5),
                                     actual_at=now if i == 1 else None)
        self.client.force_authenticate(self.c1)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        self.assertEqual([m['title'] for m in d['milestones']], ['Booked', 'Dispatched', 'In Transit', 'Delivered'])
        for _ in range(3):
            self.act(s, self.nxt(s), 'complete')
        s.refresh_from_db()
        self.assertEqual(s.status, 'delivered')

    # ---- predictions
    @skipUnless(MODEL_PATH.exists(), 'train the model first: python -m shipments.ml.train_model')
    def test_prediction_has_hours_and_reasons_and_is_not_rewritten_on_every_view(self):
        s = self.shipment('express', 'perishable')
        self.client.force_authenticate(self.c1)
        d = self.client.get(f'/api/shipments/{s.pk}/').json()
        p = d['prediction']
        self.assertIsNotNone(p['predicted_delay_hours'])
        self.assertIsInstance(p['factors'], list)
        self.assertIsNotNone(d['eta']['predicted_arrival'])
        self.assertIn('latest_estimate', d['eta'])                                       # confirmed info and prediction are separate fields
        stamp = Prediction.objects.get(shipment=s, stage=1).updated_at
        self.client.get('/api/dashboard/')
        self.client.get('/api/dashboard/')
        self.assertEqual(Prediction.objects.get(shipment=s, stage=1).updated_at, stamp)   # unchanged inputs: nothing rewritten
        # a confirmed delay changes the inputs, so the prediction is recomputed
        self.client.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/api/shipments/{s.pk}/exceptions/', {
                'category': 'delay', 'description': 'Yard congestion at the origin terminal.', 'delay_hours': 12}, format='json')
        after = Prediction.objects.get(shipment=s, stage=1)
        self.assertGreater(after.updated_at, stamp)
        self.assertGreaterEqual(after.lag_hours, 11.9)

    def test_missing_model_never_blocks_operations(self):
        with patch('shipments.ml.predictor.load_model', return_value=None):
            s = self.shipment()                                                  # approval still works
            self.assertEqual(self.act(s, self.nxt(s), 'complete').status_code, 200)
            self.client.force_authenticate(self.c1)
            d = self.client.get(f'/api/shipments/{s.pk}/').json()
            self.assertEqual(self.client.get('/api/dashboard/').status_code, 200)
        self.assertIsNone(d['eta']['predicted_delay_hours'])
        self.assertIsNone(d['prediction'])


def OperationalException_count(s):
    return s.exceptions.count()
