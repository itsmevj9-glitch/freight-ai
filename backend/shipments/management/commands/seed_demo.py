# import random
# from datetime import timedelta
# from django.contrib.auth import get_user_model
# from django.core.management.base import BaseCommand
# from django.utils import timezone
# from shipments.ml.predictor import refresh_predictions
# from shipments.models import Shipment
# from shipments.serializers import ShipmentSerializer

# CITIES = [
#     "Kochi",
#     "Chennai",
#     "Bangalore",
#     "Mumbai",
#     "Delhi",
#     "Hyderabad",
#     "Pune",
#     "Coimbatore",
#     "Kolkata",
# ]
# CARGO = ["general", "perishable", "fragile", "hazardous", "bulk"]


# class Command(BaseCommand):
#     help = "Create a demo customer and a mix of sample shipments"

#     def handle(self, *args, **options):
#         random.seed(1)
#         User = get_user_model()
#         customer, created = User.objects.get_or_create(
#             username="demo", defaults={"email": "demo@example.com"}
#         )
#         if created:
#             customer.set_password("demo@12345")
#             customer.save()

#         now = timezone.now()
#         made = []
#         for _ in range(12):
#             origin, dest = random.sample(CITIES, 2)
#             planned = random.choice([12, 24, 36, 48, 72])
#             s = ShipmentSerializer().create(
#                 {
#                     "customer": customer,
#                     "origin": origin,
#                     "destination": dest,
#                     "cargo_type": random.choice(CARGO),
#                     "weight_kg": random.randint(200, 15000),
#                     "planned_transit_hours": planned,
#                     "description": "Demo shipment",
#                 }
#             )
#             # pretend the shipment was booked some time ago
#             shift = timedelta(hours=random.uniform(0, planned * 1.6))
#             Shipment.objects.filter(pk=s.pk).update(created_at=now - shift)
#             for m in s.milestones.all():
#                 m.expected_at -= shift
#                 if (
#                     m.sequence > 1 and m.expected_at < now
#                 ):  # due already: complete, usually a bit late
#                     m.actual_at = min(
#                         now, m.expected_at + timedelta(hours=random.uniform(-1, 9))
#                     )
#                 if m.sequence == 1:
#                     m.actual_at = m.expected_at
#                 m.save()
#             done = [m for m in s.milestones.all() if m.actual_at]
#             s.status = done[-1].name
#             s.save(update_fields=["status"])
#             made.append(s.pk)

#         shipments = Shipment.objects.filter(pk__in=made).prefetch_related(
#             "milestones", "predictions"
#         )
#         refresh_predictions(list(shipments))
#         self.stdout.write(
#             f"Created {len(made)} demo shipments for demo_customer (password: demo@12345)"
#         )
