from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .models import (
    Milestone,
    Notification,
    OperationalException,
    Prediction,
    Shipment,
    TrackingUpdate,
)


class TrackingUpdateSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = TrackingUpdate
        fields = [
            "id",
            "milestone",
            "kind",
            "kind_label",
            "message",
            "location",
            "occurred_at",
            "delay_hours",
            "old_eta",
            "new_eta",
            "created_by_name",
        ]


class ExceptionSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(
        source="get_category_display", read_only=True
    )
    reported_by_name = serializers.CharField(
        source="reported_by.username", read_only=True, default=None
    )

    class Meta:
        model = OperationalException
        fields = [
            "id",
            "category",
            "category_label",
            "description",
            "delay_hours",
            "milestone",
            "is_resolved",
            "resolved_at",
            "resolution_note",
            "reported_by_name",
            "created_at",
        ]


class MilestoneSerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="display_title", read_only=True)
    delay_hours = serializers.ReadOnlyField()
    is_overdue = serializers.ReadOnlyField()
    state = serializers.ReadOnlyField()
    updates = serializers.SerializerMethodField()

    class Meta:
        model = Milestone
        fields = [
            "id",
            "name",
            "code",
            "title",
            "sequence",
            "location",
            "expected_at",
            "revised_expected_at",
            "started_at",
            "actual_at",
            "delay_hours",
            "is_overdue",
            "state",
            "updates",
        ]

    def get_updates(self, obj):
        if not self.context.get("detail"):
            return []
        return TrackingUpdateSerializer(obj.updates.all(), many=True).data


class PredictionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prediction
        fields = [
            "stage",
            "delay_probability",
            "risk_level",
            "lag_hours",
            "predicted_delay_hours",
            "factors",
            "model_name",
            "updated_at",
        ]


class ShipmentSerializer(serializers.ModelSerializer):
    milestones = MilestoneSerializer(many=True, read_only=True)
    customer_name = serializers.CharField(source="customer.username", read_only=True)
    booking_reference = serializers.CharField(
        source="booking.reference", read_only=True, default=None
    )
    route_name = serializers.CharField(
        source="route.name", read_only=True, default=None
    )
    is_overdue = serializers.ReadOnlyField()
    prediction = serializers.SerializerMethodField()
    eta = serializers.SerializerMethodField()
    exceptions = serializers.SerializerMethodField()
    updates = serializers.SerializerMethodField()

    class Meta:
        model = Shipment
        fields = [
            "id",
            "shipment_id",
            "customer_name",
            "booking",
            "booking_reference",
            "route_name",
            "origin",
            "destination",
            "cargo_type",
            "weight_kg",
            "description",
            "planned_transit_hours",
            "estimated_cost",
            "status",
            "created_at",
            "is_overdue",
            "eta",
            "milestones",
            "prediction",
            "exceptions",
            "updates",
        ]
        read_only_fields = [
            "shipment_id",
            "booking",
            "estimated_cost",
            "status",
            "created_at",
        ]

    def _prediction(self, obj):
        if obj.status == "delivered":
            return None
        preds = list(obj.predictions.all())  # ordered latest stage first
        return preds[0] if preds else None

    def get_prediction(self, obj):
        p = self._prediction(obj)
        return PredictionSerializer(p).data if p else None

    def get_eta(self, obj):
        """Confirmed operational information and machine-learning predictions, kept apart."""
        scheduled, latest = obj.scheduled_arrival, obj.latest_estimate
        p = self._prediction(obj)
        hours = p.predicted_delay_hours if p else None
        return {
            "scheduled": scheduled,  # the original plan
            "latest_estimate": latest,  # confirmed by an administrator
            "estimate_revised": obj.estimated_arrival is not None,
            "predicted_delay_hours": hours,  # ML prediction, not a promise
            "predicted_arrival": (
                scheduled + timedelta(hours=hours)
                if scheduled and hours is not None
                else None
            ),
            "actual": obj.actual_arrival,
            "actual_delay_hours": obj.actual_delay_hours,
        }

    def get_exceptions(self, obj):
        if not self.context.get("detail"):
            return []
        return ExceptionSerializer(obj.exceptions.all(), many=True).data

    def get_updates(self, obj):
        if not self.context.get("detail"):
            return []
        return TrackingUpdateSerializer(obj.updates.all(), many=True).data

    def create(self, validated_data):
        """Kept for tests and quick demos. Real shipments come from approved booking requests."""
        from .tracking_services import build_tracking

        cost = (
            float(validated_data["weight_kg"]) * 12
            + validated_data["planned_transit_hours"] * 50
        )
        shipment = Shipment.objects.create(estimated_cost=cost, **validated_data)
        build_tracking(shipment, transit_hours=shipment.planned_transit_hours)
        return shipment


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "shipment",
            "booking",
            "conversation",
            "kind",
            "message",
            "is_read",
            "created_at",
        ]


# ---- input serializers for the administrator's tracking forms
class MilestoneActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["start", "complete", "note"])
    message = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=2000
    )
    location = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=120
    )
    occurred_at = serializers.DateTimeField(required=False)


class ExceptionCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=OperationalException.CATEGORY_CHOICES)
    description = serializers.CharField(max_length=2000)
    delay_hours = serializers.FloatField(required=False, min_value=0.1, max_value=2000)
    new_estimated_arrival = serializers.DateTimeField(required=False)
    milestone = serializers.IntegerField(required=False)


class ResolveSerializer(serializers.Serializer):
    note = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=2000
    )
