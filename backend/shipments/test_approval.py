from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import BookingRequest, CargoCategory, Notification, RouteOption, Shipment

User = get_user_model()
REASON = {
    "category": "insufficient_capacity",
    "message": "No space on that departure, please try next week.",
}


class ApprovalWorkflowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_catalog", verbosity=0)
        cls.c1 = User.objects.create_user("c1", "c1@x.com", "Pass12345!")
        cls.c2 = User.objects.create_user("c2", "c2@x.com", "Pass12345!")
        cls.admin = User.objects.create_user(
            "boss", "b@x.com", "Pass12345!", role="admin"
        )
        cls.admin2 = User.objects.create_user(
            "boss2", "b2@x.com", "Pass12345!", role="admin"
        )
        cls.day = (timezone.localdate() + timedelta(days=3)).isoformat()
        cls.cat = CargoCategory.objects.get(slug="agri-grains")

    def route(self, service, o="Kochi", d="Chennai"):
        return RouteOption.objects.get(origin=o, destination=d, service_type=service)

    def submit(self, user=None, service="express", **kw):
        self.client.force_authenticate(user or self.c1)
        body = dict(
            cargo_category=self.cat.pk,
            cargo_description="Rice bags",
            quantity=100,
            total_weight_kg="5000",
            route=self.route(service).pk,
            preferred_dispatch_date=self.day,
            special_handling=[],
        )
        body.update(kw)
        r = self.client.post("/api/bookings/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["id"]

    def act(self, bid, action, data=None, user=None):
        self.client.force_authenticate(user or self.admin)
        return self.client.post(
            f"/api/bookings/{bid}/{action}/", data or {}, format="json"
        )

    # ---- permissions
    def test_customers_cannot_decide_their_own_requests(self):
        bid = self.submit()
        self.assertEqual(self.act(bid, "approve", user=self.c1).status_code, 403)
        self.assertEqual(self.act(bid, "reject", REASON, user=self.c1).status_code, 403)
        self.client.force_authenticate(self.c1)
        self.assertEqual(self.client.get("/api/bookings/summary/").status_code, 403)
        self.assertEqual(BookingRequest.objects.get(pk=bid).status, "pending")

    # ---- rejection
    def test_rejection_needs_valid_reason_and_message(self):
        bid = self.submit()
        self.assertEqual(
            self.act(bid, "reject", {"category": "other"}).status_code, 400
        )
        self.assertEqual(
            self.act(bid, "reject", {"category": "other", "message": "no"}).status_code,
            400,
        )
        self.assertEqual(
            self.act(
                bid, "reject", {"category": "zzz", "message": "x" * 20}
            ).status_code,
            400,
        )
        self.assertEqual(BookingRequest.objects.get(pk=bid).status, "pending")

    def test_rejection_saved_and_customer_notified_with_explanation(self):
        bid = self.submit()
        r = self.act(bid, "reject", REASON)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(
            (d["status"], d["decision_category"]), ("rejected", "insufficient_capacity")
        )
        self.assertTrue(
            d["decided_at"] and d["decision_message"] and d["decided_by_name"] == "boss"
        )
        n = Notification.objects.get(user=self.c1, kind="booking_rejected")
        self.assertIn("No space on that departure", n.message)
        self.client.force_authenticate(self.c1)
        mine = self.client.get(f"/api/bookings/{bid}/").json()
        self.assertEqual(mine["decision_message"], REASON["message"])
        self.assertEqual(Shipment.objects.count(), 0)

    def test_decided_requests_cannot_be_decided_again(self):
        bid = self.submit()
        self.act(bid, "reject", REASON)
        self.assertEqual(self.act(bid, "reject", REASON).status_code, 400)
        self.assertEqual(self.act(bid, "approve").status_code, 400)
        self.assertEqual(
            Notification.objects.filter(kind="booking_rejected").count(), 1
        )

    def test_rejected_request_can_be_revised_by_owner_only(self):
        bid = self.submit()
        self.act(bid, "reject", REASON)
        self.assertEqual(self.submit(revised_from=bid) and 1, 1)  # owner c1
        self.client.force_authenticate(self.c2)
        r = self.client.post(
            "/api/bookings/",
            dict(
                cargo_category=self.cat.pk,
                cargo_description="Rice",
                quantity=1,
                total_weight_kg="1000",
                route=self.route("express").pk,
                preferred_dispatch_date=self.day,
                revised_from=bid,
            ),
            format="json",
        )
        self.assertEqual(r.status_code, 400)

    # ---- approval
    def test_approval_creates_tracked_shipment(self):
        bid = self.submit()
        r = self.act(bid, "approve", {"message": "Bring cargo to the terminal."})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d["status"], "approved")
        s = Shipment.objects.get(pk=d["shipment_pk"])
        self.assertEqual(
            (s.customer, s.booking_id, s.route_id),
            (self.c1, bid, self.route("express").pk),
        )
        self.assertGreater(s.milestones.count(), 10)  # route-specific journey
        self.assertEqual(s.milestones.filter(actual_at__isnull=False).count(), 2)
        self.assertFalse(s.is_overdue)
        self.assertEqual(float(s.estimated_cost), float(d["confirmed_cost"]))
        self.assertEqual(
            Notification.objects.filter(user=self.c1, kind="booking_approved").count(),
            1,
        )
        self.client.force_authenticate(self.c1)
        self.assertEqual(self.client.get(f"/api/shipments/{s.pk}/").status_code, 200)
        self.client.force_authenticate(self.c2)
        self.assertEqual(self.client.get(f"/api/shipments/{s.pk}/").status_code, 404)

    def test_approval_is_idempotent_no_duplicate_shipment(self):
        bid = self.submit()
        self.act(bid, "approve")
        self.assertEqual(self.act(bid, "approve").status_code, 400)
        self.assertEqual(Shipment.objects.count(), 1)
        self.assertEqual(
            Notification.objects.filter(kind="booking_approved").count(), 1
        )

    def test_admin_can_set_cost_and_dispatch_time(self):
        bid = self.submit()
        when = (timezone.now() + timedelta(days=4)).isoformat()
        d = self.act(
            bid, "approve", {"confirmed_cost": "20000.00", "dispatch_at": when}
        ).json()
        self.assertEqual(float(d["confirmed_cost"]), 20000.0)
        s = Shipment.objects.get(pk=d["shipment_pk"])
        self.assertEqual(float(s.estimated_cost), 20000.0)
        dispatched = s.milestones.get(name="dispatched")
        self.assertAlmostEqual(
            dispatched.expected_at.timestamp(),
            timezone.now().timestamp() + 4 * 86400,
            delta=120,
        )

    def test_bad_approval_inputs(self):
        bid = self.submit()
        past = (timezone.now() - timedelta(days=2)).isoformat()
        self.assertEqual(
            self.act(bid, "approve", {"dispatch_at": past}).status_code, 400
        )
        self.assertEqual(
            self.act(bid, "approve", {"confirmed_cost": "0"}).status_code, 400
        )
        self.assertEqual(BookingRequest.objects.get(pk=bid).status, "pending")
        self.assertEqual(Shipment.objects.count(), 0)

    def test_admin_can_assign_a_different_service(self):
        bid = self.submit(service="express")
        std = self.route("standard")
        d = self.act(bid, "approve", {"route": std.pk}).json()
        s = Shipment.objects.get(pk=d["shipment_pk"])
        self.assertEqual(s.route_id, std.pk)
        self.assertEqual(s.planned_transit_hours, std.transit_hours)
        self.assertTrue(any("Service changed" in e["message"] for e in d["events"]))

    def test_cannot_assign_service_on_other_corridor(self):
        bid = self.submit()
        other = self.route("express", "Mumbai", "Pune")
        self.assertEqual(self.act(bid, "approve", {"route": other.pk}).status_code, 400)

    def test_approval_blocked_when_service_cannot_take_cargo(self):
        bid = self.submit()
        cat = CargoCategory.objects.get(slug="perishable")
        # service is changed to one that does not carry the cargo type
        BookingRequest.objects.filter(pk=bid).update(cargo_category=cat)
        r = self.act(bid, "approve", {"route": self.route("standard").pk})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Cannot approve", r.json()["detail"])
        self.assertEqual(Shipment.objects.count(), 0)

    # ---- admin view
    def test_admin_list_filter_search_and_summary(self):
        a = self.submit(self.c1)
        b = self.submit(self.c2)
        self.act(a, "reject", REASON)
        self.client.force_authenticate(self.admin)
        self.assertEqual(
            len(self.client.get("/api/bookings/?status=pending").json()), 1
        )
        self.assertEqual(len(self.client.get("/api/bookings/?q=c2").json()), 1)
        s = self.client.get("/api/bookings/summary/").json()
        self.assertEqual((s["counts"]["pending"], s["counts"]["rejected"]), (1, 1))
        self.assertEqual(len(s["rejection_categories"]), 7)
        d = self.client.get(f"/api/bookings/{b}/").json()
        self.assertIn("capacity", d)
        self.assertEqual(d["customer_name"], "c2")

    def test_shipment_exceptions_do_not_touch_approval(self):
        bid = self.submit()
        sid = self.act(bid, "approve").json()["shipment_pk"]
        s = Shipment.objects.get(pk=sid)
        m = s.milestones.filter(actual_at__isnull=True).first()
        m.expected_at = timezone.now() - timedelta(days=1)
        m.save()
        self.assertTrue(Shipment.objects.get(pk=sid).is_overdue)
        self.assertEqual(BookingRequest.objects.get(pk=bid).status, "approved")
