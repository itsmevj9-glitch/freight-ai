from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from .testing import BaseAPITestCase as APITestCase

from .models import BookingRequest, CargoCategory, Notification, RouteOption, Shipment

User = get_user_model()


class BookingRequestTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        cls.c1 = User.objects.create_user('c1', 'c1@x.com', 'Pass12345!')
        cls.c2 = User.objects.create_user('c2', 'c2@x.com', 'Pass12345!')
        cls.admin = User.objects.create_user('boss', 'b@x.com', 'Pass12345!', role='admin')
        cls.superuser = User.objects.create_user('root', 'r@x.com', 'Pass12345!', role='admin', is_superuser=True)
        cls.day = (timezone.localdate() + timedelta(days=3)).isoformat()
        cls.cat = {c.slug: c.pk for c in CargoCategory.objects.all()}

    def as_user(self, user):
        self.client.force_authenticate(user)

    def route(self, service='express', o='Kochi', d='Chennai'):
        return RouteOption.objects.get(origin=o, destination=d, service_type=service)

    def body(self, **kw):
        data = dict(cargo_category=self.cat['agri-grains'], cargo_description='Rice bags', quantity=100,
                    total_weight_kg='5000', route=self.route().pk, preferred_dispatch_date=self.day,
                    special_handling=['Keep dry (covered wagon)'], additional_instructions='')
        data.update(kw)
        return data

    def post(self, **kw):
        return self.client.post('/api/bookings/', self.body(**kw), format='json')

    # ---- catalogue and search
    def test_catalogue_and_network(self):
        self.as_user(self.c1)
        cats = self.client.get('/api/cargo-categories/').json()
        self.assertEqual(len(cats), 10)
        self.assertIn('Chennai', self.client.get('/api/routes/network/').json()['network']['Kochi'])

    def test_search_returns_comparison_data(self):
        self.as_user(self.c1)
        q = f"origin=Kochi&destination=Chennai&cargo_category={self.cat['agri-grains']}&weight_kg=5000&dispatch_date={self.day}"
        r = self.client.get('/api/routes/search/?' + q).json()
        self.assertEqual(len(r['options']), 2)
        o = r['options'][0]
        for key in ('estimated_cost', 'transit_hours', 'avg_delay_hours', 'scheduled_arrival',
                    'typical_arrival', 'capacity', 'via', 'restrictions', 'suitable'):
            self.assertIn(key, o)
        self.assertIn('estimates', r['disclaimer'])

    def test_unsuitable_route_explains_why_and_no_route_message(self):
        self.as_user(self.c1)
        q = f"origin=Kochi&destination=Chennai&cargo_category={self.cat['perishable']}&weight_kg=5000&dispatch_date={self.day}"
        std = [o for o in self.client.get('/api/routes/search/?' + q).json()['options'] if o['service_type'] == 'standard'][0]
        self.assertFalse(std['suitable'])
        self.assertTrue(std['unsuitable_reasons'])
        q = f"origin=Kochi&destination=Delhi&cargo_category={self.cat['agri-grains']}&weight_kg=5000&dispatch_date={self.day}"
        r = self.client.get('/api/routes/search/?' + q).json()
        self.assertEqual(r['options'], [])
        self.assertTrue(r['message'])

    def test_search_validation(self):
        self.as_user(self.c1)
        q = f"origin=Kochi&destination=Kochi&cargo_category={self.cat['agri-grains']}&weight_kg=5000&dispatch_date={self.day}"
        self.assertEqual(self.client.get('/api/routes/search/?' + q).status_code, 400)
        self.assertEqual(self.client.get('/api/routes/search/').status_code, 400)

    def test_maintenance_block_flags_route(self):
        self.as_user(self.c1)
        day = (timezone.localdate() + timedelta(days=12)).isoformat()
        q = f"origin=Mumbai&destination=Delhi&cargo_category={self.cat['containers']}&weight_kg=3000&dispatch_date={day}"
        std = [o for o in self.client.get('/api/routes/search/?' + q).json()['options'] if o['service_type'] == 'standard'][0]
        self.assertFalse(std['suitable'])
        self.assertIn('maintenance', ' '.join(std['unsuitable_reasons']).lower())

    # ---- submitting
    def test_submit_creates_pending_request_not_a_shipment(self):
        self.as_user(self.c1)
        r = self.post(status='approved', customer=self.c2.pk)        # spoof attempts are ignored
        self.assertEqual(r.status_code, 201, r.content)
        b = r.json()
        self.assertEqual(b['status'], 'pending')
        self.assertEqual(b['customer_name'], 'c1')
        self.assertTrue(b['reference'].startswith('BKG-'))
        self.assertEqual(Shipment.objects.count(), 0)                 # tracking only after approval
        self.assertEqual(len(b['events']), 1)

    def test_quote_is_calculated_by_server(self):
        self.as_user(self.c1)
        b = self.post(quoted_cost='1').json()
        expected = self.route().quote(5, CargoCategory.objects.get(pk=self.cat['agri-grains']))
        self.assertEqual(float(b['quoted_cost']), float(expected))

    def test_invalid_input_is_rejected(self):
        self.as_user(self.c1)
        cases = [dict(total_weight_kg='0'), dict(quantity=0), dict(preferred_dispatch_date='2020-01-01'),
                 dict(special_handling=['nonsense']), dict(total_weight_kg='99000'),
                 dict(cargo_category=self.cat['coal-minerals']),        # express does not carry it
                 dict(cargo_description='')]
        for extra in cases:
            self.assertEqual(self.post(**extra).status_code, 400, extra)
        self.assertEqual(BookingRequest.objects.count(), 0)

    def test_notifications_on_submit_and_no_duplicates(self):
        self.as_user(self.c1)
        self.post()
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='booking_submitted').count(), 1)
        self.assertEqual(Notification.objects.filter(kind='booking_new').count(), 2)     # both admins
        from .booking_services import notify
        b = BookingRequest.objects.get()
        notify(self.c1, 'again', booking=b, kind='booking_submitted', dedupe_key=f'booking-{b.pk}-submitted')
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='booking_submitted').count(), 1)

    # ---- access control
    def test_customers_only_see_their_own_requests(self):
        self.as_user(self.c1)
        bid = self.post().json()['id']
        self.as_user(self.c2)
        self.assertEqual(self.client.get('/api/bookings/').json(), [])
        self.assertEqual(self.client.get(f'/api/bookings/{bid}/').status_code, 404)
        self.assertEqual(self.client.post(f'/api/bookings/{bid}/cancel/').status_code, 404)

    def test_requests_cannot_be_edited_or_deleted(self):
        self.as_user(self.c1)
        bid = self.post().json()['id']
        for method in ('patch', 'put', 'delete'):
            self.assertEqual(getattr(self.client, method)(f'/api/bookings/{bid}/', {}, format='json').status_code, 405)

    def test_admin_cannot_book_but_superuser_can_on_behalf(self):
        self.as_user(self.admin)
        self.assertEqual(self.post().status_code, 403)
        self.as_user(self.superuser)
        r = self.post(on_behalf_of=self.c2.pk)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['customer_name'], r.json()['created_by_name']), ('c2', 'root'))
        self.as_user(self.c1)
        self.assertEqual(self.post(on_behalf_of=self.c2.pk).status_code, 403)

    def test_admin_sees_capacity_detail(self):
        self.as_user(self.c1)
        bid = self.post().json()['id']
        self.as_user(self.admin)
        d = self.client.get(f'/api/bookings/{bid}/').json()
        self.assertIn(d['capacity']['status'], ('available', 'limited'))
        self.assertIn('disruptions', d['conflicts'])

    def test_cancel_only_by_owner_while_pending(self):
        self.as_user(self.c1)
        bid = self.post().json()['id']
        self.assertEqual(self.client.post(f'/api/bookings/{bid}/cancel/').json()['status'], 'cancelled')
        self.assertEqual(self.client.post(f'/api/bookings/{bid}/cancel/').status_code, 400)

    def test_capacity_runs_out(self):
        self.as_user(self.c1)
        codes = [self.post(total_weight_kg='60000').status_code for _ in range(6)]
        self.assertEqual(codes[:4], [201] * 4)
        self.assertEqual(codes[-1], 400)
