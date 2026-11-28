"""Lists must not get slower per row. If an endpoint runs one extra query for every shipment (the classic
"N+1" mistake), these tests fail, because the query count would grow when more data is added."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .booking_services import approve_booking, submit_booking
from .messaging_services import create_conversation, post_message
from .models import BookingRequest, CargoCategory, Notification, RouteOption, Shipment
from .testing import BaseAPITestCase, settle_invoice
from .tracking_services import update_milestone

User = get_user_model()


class QueryCountTests(BaseAPITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        cls.owner = User.objects.create_user('owner', 'o@x.com', 'Pass12345!')
        cls.admin = User.objects.create_user('boss', 'b@x.com', 'Pass12345!', role='admin')
        cls.cat = CargoCategory.objects.get(slug='agri-grains')
        cls.route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')

    def add(self, n):
        for i in range(n):
            b = BookingRequest.objects.create(
                customer=self.owner, created_by=self.owner, cargo_category=self.cat, cargo_description='Rice', quantity=1,
                total_weight_kg=500, origin='Kochi', destination='Chennai', route=self.route,
                preferred_dispatch_date=timezone.localdate() + timedelta(days=2 + i % 5), quoted_cost=1000,
                quoted_transit_hours=self.route.transit_hours)
            submit_booking(b, self.owner)
            approve_booking(b.pk, self.admin)
            create_conversation(self.owner, f'Q{i}', 'general', 'Hello')
        Notification.objects.bulk_create([Notification(user=self.owner, message=f'n{i}') for i in range(n)])

    def count(self, user, url):
        self.client.force_authenticate(user)
        self.client.get(url)                                  # warm up: the first call may fill predictions
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return len(ctx)

    def test_lists_do_not_run_extra_queries_per_row(self):
        urls = [(self.owner, '/api/shipments/'), (self.admin, '/api/shipments/'), (self.owner, '/api/dashboard/'),
                (self.admin, '/api/dashboard/'), (self.admin, '/api/bookings/'), (self.owner, '/api/bookings/'),
                (self.admin, '/api/conversations/'), (self.owner, '/api/conversations/'), (self.owner, '/api/notifications/')]
        self.add(2)
        small = {(u.username, url): self.count(u, url) for u, url in urls}
        self.add(12)
        for (u, url) in urls:
            big = self.count(u, url)
            with self.subTest(url=url, user=u.username):
                self.assertLessEqual(big, small[(u.username, url)] + 1,
                                     f'{url} ran {small[(u.username, url)]} queries for 2 rows but {big} for 14: an N+1 problem')

    def test_shipment_detail_does_not_grow_with_its_history(self):
        self.add(1)
        s = Shipment.objects.get()
        settle_invoice(s.invoice, self.admin)
        url = f'/api/shipments/{s.pk}/'
        few = self.count(self.owner, url)
        for _ in range(5):
            m = s.milestones.filter(actual_at__isnull=True).first()
            update_milestone(s.pk, m.pk, self.admin, 'note', message='Progress note')
            update_milestone(s.pk, m.pk, self.admin, 'complete', message='Done')
        many = self.count(self.owner, url)
        self.assertLessEqual(many, few + 1, f'{few} queries with a short history but {many} with a long one')

    def test_chat_polling_is_cheap(self):
        c = create_conversation(self.owner, 'Hi', 'general', 'Hello')
        for i in range(30):
            post_message(c, self.admin if i % 2 else self.owner, f'message {i}')
        self.client.force_authenticate(self.owner)
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get(f'/api/conversations/{c.pk}/messages/?after=999999')
        self.assertEqual((r.status_code, r.json()), (200, []))
        self.assertLessEqual(len(ctx), 4)                    # polled every 5 seconds per open chat
