import logging

from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .ml.predictor import refresh_predictions
from .models import Milestone, Notification, OperationalException, Shipment
from .permissions import IsAdminRole
from .serializers import (
    ExceptionCreateSerializer,
    MilestoneActionSerializer,
    NotificationSerializer,
    ResolveSerializer,
    ShipmentSerializer,
)
from .services import check_overdue
from .tracking_services import report_exception, resolve_exception, update_milestone

log = logging.getLogger(__name__)


def safe_refresh(shipments):
    """A missing or broken ML model must never turn a booking into a 500 error."""
    try:
        return refresh_predictions(shipments)
    except Exception:
        log.exception("Prediction refresh failed")
        return {}


class ShipmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ShipmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Shipments are created only when an administrator approves a booking request.
    # Official records only change through controlled actions (such as completing a milestone).

    def get_queryset(self):
        qs = Shipment.objects.prefetch_related(
            "milestones__updates__created_by",
            "predictions",
            "updates__created_by",
            "exceptions__reported_by",
        ).select_related("customer", "booking", "route")
        user = self.request.user
        return qs if user.role == "admin" else qs.filter(customer=user)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["detail"] = self.action in (
            "retrieve",
            "update_milestone",
            "report_exception",
            "resolve_exception",
        )
        return ctx

    def _fresh(self, pk):
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    # Only administrators change official tracking records. Customers can only read them.
    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAdminRole],
        url_path=r"milestones/(?P<milestone_id>\d+)/update",
    )
    def update_milestone(self, request, pk=None, milestone_id=None):
        shipment = self.get_object()
        milestone = get_object_or_404(Milestone, pk=milestone_id, shipment=shipment)
        data = MilestoneActionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._fresh(
            update_milestone(
                shipment.pk, milestone.pk, request.user, **data.validated_data
            )
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAdminRole],
        url_path="exceptions",
    )
    def report_exception(self, request, pk=None):
        shipment = self.get_object()
        data = ExceptionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        return self._fresh(
            report_exception(
                shipment.pk,
                request.user,
                v["category"],
                v["description"],
                delay_hours=v.get("delay_hours"),
                new_eta=v.get("new_estimated_arrival"),
                milestone_id=v.get("milestone"),
            )
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAdminRole],
        url_path=r"exceptions/(?P<exception_id>\d+)/resolve",
    )
    def resolve_exception(self, request, pk=None, exception_id=None):
        shipment = self.get_object()
        get_object_or_404(OperationalException, pk=exception_id, shipment=shipment)
        data = ResolveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._fresh(
            resolve_exception(
                shipment.pk, exception_id, request.user, data.validated_data["note"]
            )
        )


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
