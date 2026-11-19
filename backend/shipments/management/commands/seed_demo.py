"""Create demo shipments that went through the real approval and tracking code.

Run once:  python manage.py seed_demo        (use --force to add another set)
Everything is simulated sample data. Nothing here comes from a real railway system."""
import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from shipments.booking_services import create_shipment_for_booking
from shipments.payment_services import submit_bank_payment, verify_payment
from shipments.ml.predictor import refresh_predictions
from shipments.models import (BookingEvent, BookingRequest, CargoCategory, Notification, RouteOption,
                              Shipment)
from shipments.tracking_services import report_exception, update_milestone

# (origin, destination, service, cargo slug, tonnes, hours since approval, extra: 'delay' or '', payment: full / pending / none)
SCENARIOS = [
    ('Kochi', 'Chennai', 'express', 'containers', 18, 150, '', 'full'),             # long finished: delivered, paid
    ('Mumbai', 'Pune', 'express', 'machinery', 9, 100, '', 'full'),                 # delivered, paid
    ('Kochi', 'Bangalore', 'standard', 'steel-metal', 30, 26, '', 'full'),          # on its way, paid
    ('Chennai', 'Hyderabad', 'standard', 'agri-grains', 22, 40, 'delay', 'full'),   # on its way, delayed, paid
    ('Delhi', 'Kolkata', 'standard', 'coal-minerals', 45, 30, '', 'full'),
    ('Bangalore', 'Hyderabad', 'express', 'perishable', 6, 14, 'delay', 'full'),
    ('Kochi', 'Mumbai', 'standard', 'chemicals', 12, 6, '', 'pending'),             # a bank transfer reported, waiting for verification
    ('Pune', 'Hyderabad', 'standard', 'vehicles', 8, 1, '', 'none'),                # just approved, invoice issued, nothing paid yet
    ('Chennai', 'Bangalore', 'standard', 'steel-metal', 20, 60, '', 'none'),        # advance overdue, stuck before dispatch until paid
]
NOTES = ['Handled as planned.', 'Checked and cleared.', 'On schedule.', 'Completed without issues.']


class Command(BaseCommand):
    help = 'Create a demo customer and shipments at different stages (simulated data)'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Add another set even if demo data exists')

    def handle(self, *args, force=False, **options):
        User = get_user_model()
        admin = User.objects.filter(role='admin').first()
        if not admin:
            raise CommandError("There is no administrator. Set a user's role to 'admin' first.")
        if not CargoCategory.objects.exists() or not RouteOption.objects.exists():
            raise CommandError('Run  python manage.py seed_catalog  first.')
        customer, created = User.objects.get_or_create(username='demo_customer', defaults={'email': 'demo@example.com'})
        if created:
            customer.set_password('Demo@12345')
            customer.save()
        if BookingRequest.objects.filter(customer=customer).exists() and not force:
            raise CommandError('Demo bookings already exist. Use --force to add more.')

        random.seed(7)
        now = timezone.now()
        made = []
        for n, (origin, dest, service, slug, tonnes, hours_ago, extra, pay) in enumerate(SCENARIOS, start=1):
            route = RouteOption.objects.get(origin=origin, destination=dest, service_type=service)
            cat = CargoCategory.objects.get(slug=slug)
            approved_at = now - timedelta(hours=hours_ago)
            fresh = pay in ('pending', 'none') and hours_ago <= 6          # a just-approved shipment has days before dispatch
            dispatch_at = approved_at + timedelta(hours=72 if fresh else min(20, max(3, route.transit_hours * 0.25)))
            cost = route.quote(tonnes, cat)
            booking = BookingRequest.objects.create(
                customer=customer, created_by=customer, cargo_category=cat, cargo_description=f'Demo {cat.name.lower()}',
                quantity=random.randint(5, 80), total_weight_kg=Decimal(tonnes * 1000), origin=origin, destination=dest,
                route=route, preferred_dispatch_date=dispatch_at.date(), special_handling=[],
                quoted_cost=cost, quoted_transit_hours=route.transit_hours, quoted_avg_delay_hours=route.avg_delay_hours,
                status='approved', submitted_at=approved_at - timedelta(hours=3), decided_at=approved_at,
                decided_by=admin, confirmed_cost=cost, decision_message='Approved (demo).')
            BookingEvent.objects.create(booking=booking, action='submitted', actor=customer)
            BookingEvent.objects.create(booking=booking, action='approved', actor=admin, message='Approved (demo).')
            shipment = create_shipment_for_booking(booking, route, cost, dispatch_at, admin, approved_at=approved_at)
            Shipment.objects.filter(pk=shipment.pk).update(created_at=approved_at)
            invoice = shipment.invoice
            if pay in ('full', 'pending'):                     # the customer reports a bank transfer; an administrator verifies it
                p = submit_bank_payment(invoice.pk, customer, invoice.balance_due, f'DEMOUTR{n:02d}{random.randint(100000, 999999)}',
                                        timezone.localtime(approved_at).date(), 'Demo payment')
                if pay == 'full':
                    verify_payment(p.pk, admin, note='Demo: matched to the bank statement')

            # replay the journey up to "now": each step is done around its planned time, sometimes a bit late
            prev = approved_at
            for m in shipment.milestones.filter(actual_at__isnull=True):
                if m.expected_at > now:
                    break
                when = min(now - timedelta(minutes=1), max(prev + timedelta(minutes=5),
                           m.expected_at + timedelta(hours=random.uniform(-0.5, 2.5))))
                try:
                    update_milestone(shipment.pk, m.pk, admin, 'complete', message=random.choice(NOTES), occurred_at=when)
                except ValidationError:                        # unpaid: dispatch clearance is held until the invoice is settled
                    break
                prev = when
            shipment.refresh_from_db()
            if extra == 'delay' and shipment.status != 'delivered':
                report_exception(shipment.pk, admin, 'weather' if service == 'standard' else 'congestion',
                                 'Heavy rain on the route has slowed trains. Revised arrival time given.',
                                 delay_hours=8 if service == 'standard' else 5)
            made.append(shipment.pk)

        shipments = Shipment.objects.filter(pk__in=made).prefetch_related('milestones', 'predictions')
        refresh_predictions(list(shipments), force=True)
        Notification.objects.filter(user=customer).update(is_read=True)         # keep the demo bell tidy
        self.stdout.write(self.style.SUCCESS(
            f'Created {len(made)} demo shipments for demo_customer (password: Demo@12345). Simulated data.'))
