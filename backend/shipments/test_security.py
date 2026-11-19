"""Access control, tried for EVERY API endpoint as four different people:
anonymous, the owner, another customer, and an administrator.

If someone adds an endpoint and forgets to add it here, test_every_endpoint_is_in_the_matrix fails."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import transaction
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLResolver
from django.utils import timezone

from .booking_services import approve_booking, submit_booking
from .messaging_services import create_conversation
from .models import BookingRequest, CargoCategory, Invoice, Notification, OperationalException, Payment, RouteOption
from .testing import BaseAPITestCase
from .tracking_services import report_exception

User = get_user_model()
PUBLIC = {'LoginView', 'RegisterView', 'TokenRefreshView', 'PaymentWebhookView'}      # reachable without logging in (the webhook is protected by a signature instead)
DENIED = {401, 403, 404, 405}                                    # what "no" looks like
EVERYONE = {'owner', 'other', 'admin'}                           # any logged-in user


def endpoint_names():
    """Every named or class-based route under /api/."""
    names = set()

    def walk(patterns, prefix=''):
        for p in patterns:
            route = prefix + str(p.pattern)
            if isinstance(p, URLResolver):
                walk(p.url_patterns, route)
                continue
            if not route.startswith('api/') or 'format' in route or route == 'api/':
                continue
            cls = getattr(p.callback, 'cls', None) or getattr(p.callback, 'view_class', None)
            names.add(p.name or cls.__name__)
    walk(get_resolver().url_patterns)
    names.discard('api-root')
    return names


class AccessMatrixTests(BaseAPITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        mk = lambda n, **k: User.objects.create_user(n, f'{n}@x.com', 'Pass12345!', **k)
        cls.owner, cls.other, cls.admin = mk('owner'), mk('other'), mk('boss', role='admin')
        cat = CargoCategory.objects.get(slug='agri-grains')
        cls.route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')
        cls.day = timezone.localdate() + timedelta(days=3)

        def booking():
            b = BookingRequest.objects.create(
                customer=cls.owner, created_by=cls.owner, cargo_category=cat, cargo_description='Rice', quantity=5,
                total_weight_kg=2000, origin='Kochi', destination='Chennai', route=cls.route,
                preferred_dispatch_date=cls.day, quoted_cost=cls.route.quote(2, cat),
                quoted_transit_hours=cls.route.transit_hours)
            return submit_booking(b, cls.owner)
        cls.booking = booking()                                         # stays pending: used by cancel / approve / reject
        cls.ship = BookingRequest.objects.get(pk=approve_booking(booking().pk, cls.admin)).shipment
        cls.milestone = cls.ship.milestones.filter(actual_at__isnull=True).first()
        report_exception(cls.ship.pk, cls.admin, 'delay', 'Wagon fault at the yard.', delay_hours=3)
        cls.exc = OperationalException.objects.get(shipment=cls.ship)
        cls.conv = create_conversation(cls.owner, 'Hello', 'general', 'Is my load on time?')
        cls.note = Notification.objects.create(user=cls.owner, message='Test alert')
        cls.invoice = cls.ship.invoice
        cls.refund = Payment.objects.create(invoice=cls.invoice, kind='refund', method='bank_transfer', status='refund_due', claimed_amount=10, submitted_by=cls.owner)
        cls.pending = Payment.objects.create(invoice=cls.invoice, method='bank_transfer', status='pending_verification', claimed_amount=100,
                                             reference='SECTEST0001', paid_on=cls.day - timedelta(days=3), submitted_by=cls.owner)

    def rows(self):
        r = reverse
        sid, bid, cid = self.ship.pk, self.booking.pk, self.conv.pk
        booking_body = dict(cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice',
                            quantity=1, total_weight_kg='100', route=self.route.pk,
                            preferred_dispatch_date=self.day.isoformat())
        T = lambda *k: set(k)
        return [
            # name, method, url, body, who may do it
            ('DashboardView', 'GET', r('shipment-list').replace('shipments', 'dashboard'), None, EVERYONE),
            ('MeView', 'GET', '/api/me/', None, EVERYONE),
            ('RouteNetworkView', 'GET', '/api/routes/network/', None, EVERYONE),
            ('RouteSearchView', 'GET', '/api/routes/search/', None, EVERYONE),
            ('AnnouncementView', 'POST', '/api/announcements/', {'title': 'Closed Sunday', 'body': 'The terminal is closed on Sunday.'}, T('admin')),
            ('cargo-category-list', 'GET', r('cargo-category-list'), None, EVERYONE),
            ('cargo-category-detail', 'GET', r('cargo-category-detail', args=[CargoCategory.objects.first().pk]), None, EVERYONE),
            ('booking-list', 'GET', r('booking-list'), None, EVERYONE),
            ('booking-list', 'POST', r('booking-list'), booking_body, T('owner', 'other')),
            ('booking-detail', 'GET', r('booking-detail', args=[bid]), None, T('owner', 'admin')),
            ('booking-detail', 'PATCH', r('booking-detail', args=[bid]), {'status': 'approved'}, T()),
            ('booking-detail', 'PUT', r('booking-detail', args=[bid]), {'status': 'approved'}, T()),
            ('booking-detail', 'DELETE', r('booking-detail', args=[bid]), None, T()),
            ('booking-cancel', 'POST', r('booking-cancel', args=[bid]), None, T('owner')),
            ('booking-approve', 'POST', r('booking-approve', args=[bid]), {}, T('admin')),
            ('booking-reject', 'POST', r('booking-reject', args=[bid]), {'category': 'other', 'message': 'No space on that date.'}, T('admin')),
            ('booking-summary', 'GET', r('booking-summary'), None, T('admin')),
            ('shipment-list', 'GET', r('shipment-list'), None, EVERYONE),
            ('shipment-detail', 'GET', r('shipment-detail', args=[sid]), None, T('owner', 'admin')),
            ('shipment-detail', 'DELETE', r('shipment-detail', args=[sid]), None, T()),
            ('shipment-update-milestone', 'POST', r('shipment-update-milestone', args=[sid, self.milestone.pk]), {'action': 'complete'}, T('admin')),
            ('shipment-report-exception', 'POST', r('shipment-report-exception', args=[sid]), {'category': 'weather', 'description': 'Heavy rain on the line.', 'delay_hours': 2}, T('admin')),
            ('shipment-resolve-exception', 'POST', r('shipment-resolve-exception', args=[sid, self.exc.pk]), {'note': 'Fixed'}, T('admin')),
            ('conversation-list', 'GET', r('conversation-list'), None, EVERYONE),
            ('conversation-list', 'POST', r('conversation-list'), {'topic': 'general', 'message': 'A question about my load.'}, T('owner', 'other')),
            ('conversation-detail', 'GET', r('conversation-detail', args=[cid]), None, T('owner', 'admin')),
            ('conversation-detail', 'PATCH', r('conversation-detail', args=[cid]), {'status': 'resolved'}, T()),
            ('conversation-detail', 'DELETE', r('conversation-detail', args=[cid]), None, T()),
            ('conversation-messages', 'GET', r('conversation-messages', args=[cid]), None, T('owner', 'admin')),
            ('conversation-messages', 'POST', r('conversation-messages', args=[cid]), {'body': 'Hello again'}, T('owner', 'admin')),
            ('conversation-read', 'POST', r('conversation-read', args=[cid]), None, T('owner', 'admin')),
            ('conversation-resolve', 'POST', r('conversation-resolve', args=[cid]), None, T('admin')),
            ('conversation-reopen', 'POST', r('conversation-reopen', args=[cid]), None, T('admin')),
            ('conversation-summary', 'GET', r('conversation-summary'), None, T('admin')),
            ('conversation-unread-count', 'GET', r('conversation-unread-count'), None, EVERYONE),
            ('notification-list', 'GET', r('notification-list'), None, EVERYONE),
            ('notification-detail', 'GET', r('notification-detail', args=[self.note.pk]), None, T('owner')),
            ('notification-read', 'POST', r('notification-read', args=[self.note.pk]), None, T('owner')),
            ('notification-read-all', 'POST', r('notification-read-all'), None, EVERYONE),
            ('notification-unread-count', 'GET', r('notification-unread-count'), None, EVERYONE),
            ('invoice-list', 'GET', r('invoice-list'), None, EVERYONE),
            ('invoice-detail', 'GET', r('invoice-detail', args=[self.invoice.pk]), None, T('owner', 'admin')),
            ('invoice-detail', 'DELETE', r('invoice-detail', args=[self.invoice.pk]), None, T()),
            ('invoice-summary', 'GET', r('invoice-summary'), None, EVERYONE),
            ('invoice-pay-bank', 'POST', r('invoice-pay-bank', args=[self.invoice.pk]), {'amount': '10', 'reference': 'SECTEST9999', 'paid_on': (timezone.localdate()).isoformat()}, T('owner')),
            ('invoice-pay-online', 'POST', r('invoice-pay-online', args=[self.invoice.pk]), {}, T('owner')),
            ('invoice-allow-dispatch', 'POST', r('invoice-allow-dispatch', args=[self.invoice.pk]), {'reason': 'Trusted account, pays monthly.'}, T('admin')),
            ('invoice-refund', 'POST', r('invoice-refund', args=[self.invoice.pk]), {'amount': '1', 'reason': 'Test refund of one rupee'}, T('admin')),
            ('payment-list', 'GET', r('payment-list'), None, EVERYONE),
            ('payment-detail', 'GET', r('payment-detail', args=[self.pending.pk]), None, T('owner', 'admin')),
            ('payment-detail', 'PATCH', r('payment-detail', args=[self.pending.pk]), {'status': 'verified'}, T()),
            ('payment-verify', 'POST', r('payment-verify', args=[self.pending.pk]), {}, T('admin')),
            ('payment-reject', 'POST', r('payment-reject', args=[self.pending.pk]), {'category': 'other', 'reason': 'Not found in the statement.'}, T('admin')),
            ('payment-complete-refund', 'POST', r('payment-complete-refund', args=[self.refund.pk]), {'reference': 'REFUNDREF001'}, T('admin')),
            ('payment-simulate-gateway', 'POST', r('payment-simulate-gateway', args=[self.pending.pk]), {'outcome': 'success'}, T('owner')),
        ]

    def test_every_endpoint_is_in_the_matrix(self):
        covered = {row[0] for row in self.rows()} | PUBLIC
        self.assertEqual(endpoint_names() - covered, set(), 'These endpoints have no access-control test')
        self.assertEqual(covered - endpoint_names(), set(), 'These matrix rows point at endpoints that no longer exist')

    def test_who_can_do_what(self):
        users = {'owner': self.owner, 'other': self.other, 'admin': self.admin}
        checked = 0
        for name, method, url, body, allowed in self.rows():
            for actor in ('anon', 'owner', 'other', 'admin'):
                with self.subTest(endpoint=name, method=method, actor=actor):
                    with transaction.atomic():                      # undone after each try, so the next one starts clean
                        cache.clear()
                        self.client.force_authenticate(None if actor == 'anon' else users[actor])
                        code = getattr(self.client, method.lower())(url, body, format='json').status_code
                        transaction.set_rollback(True)
                    if actor in allowed:
                        self.assertNotIn(code, DENIED, f'{actor} should be allowed to {method} {name}, got {code}')
                        self.assertLess(code, 500)
                    else:
                        self.assertIn(code, DENIED, f'{actor} must NOT be allowed to {method} {name}, got {code}')
                    checked += 1
        self.assertGreater(checked, 150)

    def test_anonymous_gets_401_not_data(self):
        self.client.force_authenticate(None)
        for url in ('/api/dashboard/', '/api/shipments/', '/api/bookings/', '/api/conversations/', '/api/notifications/', '/api/me/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 401, url)
            self.assertNotIn('results', str(r.content))

    # ---- real tokens, not shortcuts
    def test_garbage_and_expired_tokens_are_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer not-a-real-token')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION='Basic dXNlcjpwYXNz')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 401)

    def test_token_of_a_deleted_or_disabled_user_stops_working(self):
        self.client.credentials()
        token = self.client.post('/api/login/', {'username': 'other', 'password': 'Pass12345!'}, format='json').json()['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(self.client.get('/api/me/').status_code, 200)
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        self.assertEqual(self.client.get('/api/me/').status_code, 401)

    def test_login_works_and_wrong_password_does_not(self):
        self.client.credentials()
        r = self.client.post('/api/login/', {'username': 'boss', 'password': 'Pass12345!'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['access'] and r.json()['refresh'])
        self.assertEqual(self.client.post('/api/token/refresh/', {'refresh': r.json()['refresh']}, format='json').status_code, 200)
        self.assertEqual(self.client.post('/api/login/', {'username': 'boss', 'password': 'wrong'}, format='json').status_code, 401)

    def test_registering_cannot_create_an_administrator(self):
        self.client.credentials()
        r = self.client.post('/api/register/', {'username': 'sneaky', 'email': 's@x.com', 'password': 'Str0ng!Pass99',
                                                'role': 'admin', 'is_superuser': True, 'is_staff': True}, format='json')
        self.assertEqual(r.status_code, 201)
        u = User.objects.get(username='sneaky')
        self.assertEqual((u.role, u.is_superuser, u.is_staff), ('customer', False, False))

    # ---- rate limits
    def test_login_is_rate_limited(self):
        self.client.credentials()
        codes = [self.client.post('/api/login/', {'username': 'boss', 'password': 'wrong'}, format='json').status_code for _ in range(13)]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(codes[-1], 429)

    def test_message_sending_is_limited_but_reading_is_not(self):
        self.client.force_authenticate(self.owner)
        url = f'/api/conversations/{self.conv.pk}/messages/'
        sent = [self.client.post(url, {'body': f'message {i}'}, format='json').status_code for i in range(44)]
        self.assertEqual(sent.count(201), 40)
        self.assertEqual(sent[-1], 429)
        self.assertTrue(all(self.client.get(url).status_code == 200 for _ in range(60)))     # polling is never blocked

    def test_booking_submission_is_limited(self):
        self.client.force_authenticate(self.owner)
        body = dict(cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice', quantity=1,
                    total_weight_kg='100', route=self.route.pk, preferred_dispatch_date=self.day.isoformat())
        codes = [self.client.post('/api/bookings/', body, format='json').status_code for _ in range(32)]
        self.assertEqual(codes.count(201), 30)
        self.assertEqual(codes[-1], 429)
