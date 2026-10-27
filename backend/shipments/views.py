import logging

from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .ml.predictor import refresh_predictions
from .models import Milestone, Notification, Shipment
from .permissions import IsAdminRole
from .serializers import NotificationSerializer, ShipmentSerializer
from .services import check_overdue

log = logging.getLogger(__name__)


def safe_refresh(shipments):
    """A missing or broken ML model must never turn a booking into a 500 error."""
    try:
        return refresh_predictions(shipments)
    except Exception:
        log.exception("Prediction refresh failed")
        return {}


class ShipmentViewSet(viewsets.ModelViewSet):
    serializer_class = ShipmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Nobody edits or deletes a shipment through the API. Official records only change
    # through controlled actions (such as completing a milestone).
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = Shipment.objects.prefetch_related(
            "milestones", "predictions"
        ).select_related("customer")
        user = self.request.user
        return qs if user.role == "admin" else qs.filter(customer=user)

    def create(self, request, *args, **kwargs):
        if request.user.role != "customer":
            raise PermissionDenied(
                "Administrators manage shipments. They do not book as customers."
            )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        # Customer comes from the logged-in user, never from the request body.
        shipment = serializer.save(customer=self.request.user)
        safe_refresh([shipment])

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAdminRole],
        url_path=r"milestones/(?P<milestone_id>\d+)/complete",
    )
    def complete_milestone(self, request, pk=None, milestone_id=None):
        shipment = self.get_object()
        milestone = get_object_or_404(Milestone, pk=milestone_id, shipment=shipment)
        if milestone.actual_at:
            raise ValidationError({"detail": "This milestone is already completed."})
        milestone.actual_at = timezone.now()
        milestone.updated_by = request.user
        milestone.save()
        shipment.status = milestone.name
        shipment.save(update_fields=["status"])

        shipment = self.get_queryset().get(
            pk=shipment.pk
        )  # fresh copy, old one has stale milestones
        safe_refresh([shipment])
        return Response(ShipmentSerializer(shipment).data)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        check_overdue()
        return Response({"count": self.get_queryset().filter(is_read=False).count()})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        n = self.get_object()
        n.is_read = True
        n.save(update_fields=["is_read"])
        return Response({"ok": True})

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        self.get_queryset().update(is_read=True)
        return Response({"ok": True})


class DashboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        check_overdue()
        qs = Shipment.objects.prefetch_related("milestones", "predictions")
        if request.user.role != "admin":
            qs = qs.filter(customer=request.user)

        shipments = list(qs.order_by("-created_at"))
        active = [s for s in shipments if s.status != "delivered"]
        risk = safe_refresh(active)
        total_cost = sum(float(s.estimated_cost) for s in shipments)

        by_cargo = [
            {
                "cargo_type": r["cargo_type"],
                "count": r["count"],
                "avg_cost": float(r["avg_cost"] or 0),
                "avg_hours": float(r["avg_hours"] or 0),
            }
            for r in qs.values("cargo_type").annotate(
                count=Count("id"),
                avg_cost=Avg("estimated_cost"),
                avg_hours=Avg("planned_transit_hours"),
            )
        ]
        return Response(
            {
                "stats": {
                    "total": len(shipments),
                    "active": len(active),
                    "completed": len(shipments) - len(active),
                    "overdue": sum(1 for s in shipments if s.is_overdue),
                    "high_risk": sum(
                        1 for r in risk.values() if r["risk_level"] == "high"
                    ),
                    "avg_cost": (
                        round(total_cost / len(shipments), 2) if shipments else 0
                    ),
                },
                "by_cargo": by_cargo,
                "recent": ShipmentSerializer(shipments[:8], many=True).data,
            }
        )
