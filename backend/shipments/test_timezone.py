"""Times written by the server (alerts, notes) are in the project's time zone and labelled, never silently UTC."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from .models import BookingRequest, CargoCategory, Notification, RouteOption
from .testing import BaseAPITestCase
from .timefmt import fmt_dt

User = get_user_model()


@override_settings(TIME_ZONE='Asia/Kolkata')
class TimeZoneTests(BaseAPITestCase):
    def test_fmt_dt_converts_and_labels(self):
        utc = timezone.datetime(2030, 1, 10, 2, 30, tzinfo=timezone.timezone.utc)
        self.assertEqual(fmt_dt(utc), '10 Jan 2030, 08:00 IST')
        self.assertEqual(fmt_dt(utc, year=False), '10 Jan, 08:00 IST')

    def test_approval_alert_and_default_dispatch_use_local_time(self):
        call_command('seed_catalog', verbosity=0)
        c = User.objects.create_user('c', 'c@x.com', 'Pass12345!')
        admin = User.objects.create_user('boss', 'b@x.com', 'Pass12345!', role='admin')
        route = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')
        day = timezone.localdate() + timedelta(days=3)
        self.client.force_authenticate(c)
        bid = self.client.post('/api/bookings/', dict(
            cargo_category=CargoCategory.objects.get(slug='agri-grains').pk, cargo_description='Rice', quantity=1,
            total_weight_kg='1000', route=route.pk, preferred_dispatch_date=day.isoformat()), format='json').json()['id']
        self.client.force_authenticate(admin)
        sid = self.client.post(f'/api/bookings/{bid}/approve/', {}, format='json').json()['shipment_pk']
        dispatched = BookingRequest.objects.get(pk=bid).shipment.milestones.get(code='dispatched')
        self.assertEqual(timezone.localtime(dispatched.expected_at).hour, 8)               # 8 am where the customers are
        text = Notification.objects.get(user=c, kind='booking_approved').message
        self.assertIn('08:00 IST', text)
        self.assertNotIn('UTC', text)
