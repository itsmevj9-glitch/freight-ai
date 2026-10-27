from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Milestone, Shipment

User = get_user_model()
BODY = {
    "origin": "Kochi",
    "destination": "Chennai",
    "cargo_type": "general",
    "weight_kg": "1000",
    "planned_transit_hours": 24,
    "description": "test",
}


class Phase1Tests(APITestCase):
    def setUp(self):
        self.c1 = User.objects.create_user("c1", "c1@x.com", "Pass12345!")
        self.c2 = User.objects.create_user("c2", "c2@x.com", "Pass12345!")
        self.admin = User.objects.create_user(
            "boss", "b@x.com", "Pass12345!", role="admin"
        )

    def book(self, user, **extra):
        self.client.force_authenticate(user)
        return self.client.post("/api/shipments/", {**BODY, **extra}, format="json")

    # --- the bug from before: customer must come from the logged-in user
    def test_booking_sets_customer_from_login(self):
        r = self.book(self.c1, customer=self.c2.pk)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Shipment.objects.get().customer, self.c1)

    def test_booking_creates_id_and_milestones(self):
        r = self.book(self.c1)
        s = Shipment.objects.get(pk=r.json()["id"])
        self.assertTrue(s.shipment_id.startswith("FRT-"))
        self.assertEqual(s.milestones.count(), 4)
        self.assertFalse(s.is_overdue)  # Booked is complete at creation

    def test_anonymous_blocked(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/shipments/").status_code, (401, 403))

    def test_customers_are_isolated(self):
        sid = self.book(self.c1).json()["id"]
        self.client.force_authenticate(self.c2)
        self.assertEqual(self.client.get("/api/shipments/").json(), [])
        self.assertEqual(self.client.get(f"/api/shipments/{sid}/").status_code, 404)

    def test_admin_cannot_book_as_customer(self):
        self.assertEqual(self.book(self.admin).status_code, 403)

    def test_no_edit_or_delete(self):
        sid = self.book(self.c1).json()["id"]
        for method in ("patch", "put", "delete"):
            r = getattr(self.client, method)(
                f"/api/shipments/{sid}/", {}, format="json"
            )
            self.assertEqual(r.status_code, 405, method)

    def test_customer_cannot_complete_milestone(self):
        sid = self.book(self.c1).json()["id"]
        m = Milestone.objects.filter(shipment_id=sid, actual_at__isnull=True).first()
        r = self.client.post(f"/api/shipments/{sid}/milestones/{m.pk}/complete/")
        self.assertEqual(r.status_code, 403)
        m.refresh_from_db()
        self.assertIsNone(m.actual_at)

    def test_admin_completes_milestone_once(self):
        sid = self.book(self.c1).json()["id"]
        m = Milestone.objects.filter(shipment_id=sid, actual_at__isnull=True).first()
        self.client.force_authenticate(self.admin)
        url = f"/api/shipments/{sid}/milestones/{m.pk}/complete/"
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 400)  # not twice
        m.refresh_from_db()
        self.assertEqual(m.updated_by, self.admin)

    def test_milestone_of_other_shipment_is_404(self):
        a = self.book(self.c1).json()["id"]
        b = self.book(self.c2).json()["id"]
        m = Milestone.objects.filter(shipment_id=b, actual_at__isnull=True).first()
        self.client.force_authenticate(self.admin)
        self.assertEqual(
            self.client.post(
                f"/api/shipments/{a}/milestones/{m.pk}/complete/"
            ).status_code,
            404,
        )

    # --- registration and roles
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
