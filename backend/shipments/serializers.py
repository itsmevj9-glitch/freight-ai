from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .models import Milestone, Notification, Prediction, Shipment


class MilestoneSerializer(serializers.ModelSerializer):
    delay_hours = serializers.ReadOnlyField()
    is_overdue = serializers.ReadOnlyField()

    class Meta:
        model = Milestone
        fields = [
            "id",
            "name",
            "sequence",
            "expected_at",
            "actual_at",
            "delay_hours",
            "is_overdue",
        ]


class PredictionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prediction
        fields = [
            "stage",
            "delay_probability",
            "risk_level",
            "lag_hours",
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
            "milestones",
            "prediction",
        ]
        read_only_fields = [
            "shipment_id",
            "booking",
            "estimated_cost",
            "status",
            "created_at",
        ]

    def get_prediction(self, obj):
        if obj.status == "delivered":
            return None
        preds = list(obj.predictions.all())
        return PredictionSerializer(preds[0]).data if preds else None

    def create(self, validated_data):
        """Kept for the seed_demo command only. Customers book through BookingRequest now."""
        cost = (
            float(validated_data["weight_kg"]) * 12
            + validated_data["planned_transit_hours"] * 50
        )
        shipment = Shipment.objects.create(estimated_cost=cost, **validated_data)
        now = timezone.now()
        total = shipment.planned_transit_hours
        offsets = [0, total * 0.1, total * 0.5, total]
        for i, (name, _) in enumerate(Shipment.STATUS_CHOICES):
            Milestone.objects.create(
                shipment=shipment,
                name=name,
                sequence=i + 1,
                expected_at=now + timedelta(hours=offsets[i]),
                actual_at=now if i == 0 else None,
            )
        return shipment


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "shipment",
            "booking",
            "kind",
            "message",
            "is_read",
            "created_at",
        ]
