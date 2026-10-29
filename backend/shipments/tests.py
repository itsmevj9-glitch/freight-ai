from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Milestone, Shipment
from .serializers import ShipmentSerializer

User = get_user_model()
BODY = {
    "origin": "Kochi",
    "destination": "Chennai",
    "cargo_type": "general",
    "weight_kg": "1000",
    "planned_transit_hours": 24,
    "description": "test",
}


def make_shipment(customer):
    """Same code path the demo seeder uses. Real shipments come from approved bookings."""
    return ShipmentSerializer().create({**BODY, "customer": customer})


class AccessControlTests(APITestCase):
    def setUp(self):
        self.c1 = User.objects.create_user("c1", "c1@x.com", "Pass12345!")
        self.c2 = User.objects.create_user("c2", "c2@x.com", "Pass12345!")
        self.admin = User.objects.create_user(
            "boss", "b@x.com", "Pass12345!", role="admin"
        )

    def test_nobody_can_create_a_shipment_directly(self):
        for user in (self.c1, self.admin):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.post("/api/shipments/", BODY, format="json").status_code,
                405,
            )
        self.assertEqual(Shipment.objects.count(), 0)

    def test_new_shipment_is_not_overdue_and_has_milestones(self):
        s = make_shipment(self.c1)
        self.assertTrue(s.shipment_id.startswith("FRT-"))
        self.assertGreaterEqual(
            s.milestones.count(), 10
        )  # a detailed journey, not four steps
        self.assertEqual(
            s.milestones.filter(actual_at__isnull=False).count(), 2
        )  # booking confirmed + allocated
        self.assertFalse(s.is_overdue)

    def test_anonymous_blocked(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/shipments/").status_code, (401, 403))

    def test_customers_are_isolated(self):
        s = make_shipment(self.c1)
        self.client.force_authenticate(self.c2)
        self.assertEqual(self.client.get("/api/shipments/").json(), [])
        self.assertEqual(self.client.get(f"/api/shipments/{s.pk}/").status_code, 404)
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.client.get("/api/shipments/").json()), 1)

    def test_no_edit_or_delete(self):
        s = make_shipment(self.c1)
        self.client.force_authenticate(self.c1)
        for method in ("patch", "put", "delete"):
            r = getattr(self.client, method)(
                f"/api/shipments/{s.pk}/", {}, format="json"
            )
            self.assertEqual(r.status_code, 405, method)

    def test_customer_cannot_update_milestones(self):
        s = make_shipment(self.c1)
        m = s.milestones.filter(actual_at__isnull=True).first()
        self.client.force_authenticate(self.c1)
        r = self.client.post(
            f"/api/shipments/{s.pk}/milestones/{m.pk}/update/",
            {"action": "complete"},
            format="json",
        )
        self.assertEqual(r.status_code, 403)
        m.refresh_from_db()
        self.assertIsNone(m.actual_at)

    def test_admin_completes_milestone_once(self):
        s = make_shipment(self.c1)
        m = s.milestones.filter(actual_at__isnull=True).first()
        self.client.force_authenticate(self.admin)
        url = f"/api/shipments/{s.pk}/milestones/{m.pk}/update/"
        self.assertEqual(
            self.client.post(url, {"action": "complete"}, format="json").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(url, {"action": "complete"}, format="json").status_code,
            400,
        )
        m.refresh_from_db()
        self.assertEqual(m.updated_by, self.admin)

    def test_milestone_of_other_shipment_is_404(self):
        a, b = make_shipment(self.c1), make_shipment(self.c2)
        m = b.milestones.filter(actual_at__isnull=True).first()
        self.client.force_authenticate(self.admin)
        r = self.client.post(
            f"/api/shipments/{a.pk}/milestones/{m.pk}/update/",
            {"action": "complete"},
            format="json",
        )
        self.assertEqual(r.status_code, 404)

    # ---- registration and roles
    def test_register_always_customer(self):
        self.client.force_authenticate(None)
        r = self.client.post(
            "/api/register/",
            {
                "username": "new",
                "email": "n@x.com",
                "password": "Str0ng!Pass99",
                "role": "admin",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(User.objects.get(username="new").role, "customer")

    @override_settings(
        AUTH_PASSWORD_VALIDATORS=[
            {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
            {
                "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"
            },
        ]
    )
    def test_register_rejects_weak_password_and_duplicate_email(self):
        self.client.force_authenticate(None)
        r = self.client.post(
            "/api/register/",
            {"username": "w", "email": "w@x.com", "password": "12345678"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        r = self.client.post(
            "/api/register/",
            {"username": "z", "email": "C1@x.com", "password": "Str0ng!Pass99"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)

    def test_login_token_has_role_and_me_endpoint(self):
        r = self.client.post(
            "/api/login/", {"username": "boss", "password": "Pass12345!"}, format="json"
        )
        self.assertEqual(r.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
        self.assertEqual(self.client.get("/api/me/").json()["role"], "admin")
