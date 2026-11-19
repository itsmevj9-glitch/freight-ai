from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .booking_services import (active_disruptions, booked_tonnes, capacity_info, check_route,
                               submit_booking)
from .models import (REJECTION_CATEGORIES, BookingEvent, BookingRequest, CargoCategory, RouteOption)


class CargoCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = CargoCategory
        fields = ['id', 'slug', 'name', 'summary', 'examples', 'handling_notes', 'quantity_unit',
                  'quantity_help', 'show_volume', 'handling_options']


class RouteSummarySerializer(serializers.ModelSerializer):
    via_list = serializers.ReadOnlyField()
    service_label = serializers.CharField(source='get_service_type_display', read_only=True)
    restriction_list = serializers.SerializerMethodField()

    class Meta:
        model = RouteOption
        fields = ['id', 'name', 'service_type', 'service_label', 'origin', 'destination', 'via_list',
                  'distance_km', 'transit_hours', 'avg_delay_hours', 'restriction_list', 'is_simulated']

    def get_restriction_list(self, obj):
        return [r.strip() for r in obj.restrictions.splitlines() if r.strip()]


class BookingEventSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source='get_action_display', read_only=True)
    actor_name = serializers.CharField(source='actor.username', read_only=True, default=None)

    class Meta:
        model = BookingEvent
        fields = ['id', 'action', 'action_label', 'actor_name', 'category', 'message', 'created_at']


class BookingRequestSerializer(serializers.ModelSerializer):
    cargo_category = serializers.PrimaryKeyRelatedField(queryset=CargoCategory.objects.filter(is_active=True))
    route = serializers.PrimaryKeyRelatedField(queryset=RouteOption.objects.filter(is_active=True))
    revised_from = serializers.PrimaryKeyRelatedField(queryset=BookingRequest.objects.all(),
                                                      required=False, allow_null=True)
    special_handling = serializers.ListField(child=serializers.CharField(max_length=80), required=False)
    on_behalf_of = serializers.IntegerField(write_only=True, required=False)

    category_name = serializers.CharField(source='cargo_category.name', read_only=True)
    category_slug = serializers.CharField(source='cargo_category.slug', read_only=True)
    quantity_unit = serializers.CharField(source='cargo_category.quantity_unit', read_only=True)
    route_detail = RouteSummarySerializer(source='route', read_only=True)
    customer_name = serializers.CharField(source='customer.username', read_only=True)
    customer_email = serializers.CharField(source='customer.email', read_only=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True, default=None)
    decided_by_name = serializers.CharField(source='decided_by.username', read_only=True, default=None)
    decision_category_label = serializers.CharField(source='get_decision_category_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    events = BookingEventSerializer(many=True, read_only=True)
    shipment_pk = serializers.SerializerMethodField()
    shipment_reference = serializers.SerializerMethodField()
    shipment_status = serializers.SerializerMethodField()
    cancellation = serializers.SerializerMethodField()
    invoice_pk = serializers.SerializerMethodField()
    invoice_number = serializers.SerializerMethodField()
    invoice_status = serializers.SerializerMethodField()
    balance_due = serializers.SerializerMethodField()
    capacity = serializers.SerializerMethodField()
    conflicts = serializers.SerializerMethodField()

    class Meta:
        model = BookingRequest
        fields = [
            'id', 'reference', 'status', 'status_label', 'customer_name', 'customer_email',
            'created_by_name', 'cargo_category', 'category_name', 'category_slug', 'quantity_unit',
            'cargo_description', 'quantity', 'total_weight_kg', 'volume_m3', 'origin', 'destination',
            'route', 'route_detail', 'preferred_dispatch_date', 'special_handling',
            'additional_instructions', 'quoted_cost', 'quoted_transit_hours', 'quoted_avg_delay_hours',
            'confirmed_cost', 'submitted_at', 'decided_at', 'decided_by_name', 'decision_category',
            'decision_category_label', 'decision_message', 'revised_from', 'created_at', 'events',
            'shipment_pk', 'shipment_reference', 'shipment_status', 'cancellation', 'invoice_pk', 'invoice_number', 'invoice_status', 'balance_due', 'capacity', 'conflicts', 'on_behalf_of',
        ]
        read_only_fields = ['reference', 'status', 'quoted_cost', 'quoted_transit_hours',
                            'quoted_avg_delay_hours', 'confirmed_cost', 'submitted_at', 'decided_at',
                            'decision_category', 'decision_message', 'origin', 'destination']

    # ---- read-only extras (the heavy ones only on the detail view)
    def get_shipment_pk(self, obj):
        s = getattr(obj, 'shipment', None)
        return s.pk if s else None

    def get_shipment_reference(self, obj):
        s = getattr(obj, 'shipment', None)
        return s.shipment_id if s else None

    def get_shipment_status(self, obj):
        s = getattr(obj, 'shipment', None)
        return s.status if s else None

    def get_cancellation(self, obj):
        if not self.context.get('detail'):
            return None
        from decimal import Decimal
        from .cancellation_services import cancellation_terms
        terms = cancellation_terms(obj)
        # money travels as exact text, like every other amount in the API
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in terms.items()} if terms else None

    def get_invoice_pk(self, obj):
        i = getattr(obj, 'invoice', None)
        return i.pk if i else None

    def get_invoice_number(self, obj):
        i = getattr(obj, 'invoice', None)
        return i.number if i else None

    def get_invoice_status(self, obj):
        i = getattr(obj, 'invoice', None)
        return i.status if i else None

    def get_balance_due(self, obj):
        i = getattr(obj, 'invoice', None)
        return i.balance_due if i else None

    def get_capacity(self, obj):
        if not self.context.get('detail') or not obj.route:
            return None
        return capacity_info(obj.route, obj.preferred_dispatch_date,
                             float(obj.total_weight_kg) / 1000, exclude_pk=obj.pk)

    def get_conflicts(self, obj):
        if not self.context.get('detail') or not obj.route:
            return None
        return {
            'disruptions': [{'title': d.title, 'reason': d.reason, 'start_date': d.start_date,
                             'end_date': d.end_date}
                            for d in active_disruptions(obj.route, obj.preferred_dispatch_date)],
            'booked_tonnes_that_week': round(booked_tonnes(obj.route, obj.preferred_dispatch_date,
                                                           exclude_pk=obj.pk), 1),
        }

    # ---- validation
    def validate_on_behalf_of(self, value):
        if not get_user_model().objects.filter(pk=value, role='customer').exists():
            raise serializers.ValidationError('That customer does not exist.')
        return value

    def validate_preferred_dispatch_date(self, value):
        today = timezone.localdate()
        if value < today:
            raise serializers.ValidationError('Choose today or a later date.')
        if value > today + timedelta(days=180):
            raise serializers.ValidationError('Dispatch can be requested up to 180 days ahead.')
        return value

    def validate(self, attrs):
        user = self.context['request'].user
        on_behalf = attrs.get('on_behalf_of')
        if user.role == 'admin':
            if not (user.is_superuser and on_behalf):
                raise PermissionDenied('Administrators review and approve bookings. Only a superuser '
                                       'may create one, and must name the customer it is for.')
            customer_id = on_behalf
        else:
            if on_behalf:
                raise PermissionDenied('You can only create bookings for your own account.')
            customer_id = user.pk

        errors = {}
        category, route = attrs['cargo_category'], attrs['route']
        tonnes = float(attrs['total_weight_kg']) / 1000

        if len(attrs['cargo_description'].strip()) < (10 if category.slug == 'other' else 3):
            errors['cargo_description'] = ['Describe the goods so the administrator can check suitability.']
        bad = [h for h in attrs.get('special_handling', []) if h not in category.handling_options]
        if bad:
            errors['special_handling'] = [f"Not available for this cargo: {', '.join(bad)}"]
        if attrs.get('volume_m3') is not None and not category.show_volume:
            attrs['volume_m3'] = None

        reasons, _ = check_route(route, category, tonnes, attrs['preferred_dispatch_date'])
        if reasons:
            errors['route'] = reasons

        rev = attrs.get('revised_from')
        if rev and (rev.customer_id != customer_id or rev.status != 'rejected'):
            errors['revised_from'] = ['Only your own rejected requests can be revised.']
        if errors:
            raise serializers.ValidationError(errors)
        attrs['_customer_id'] = customer_id
        return attrs

    def create(self, validated):
        user = self.context['request'].user
        validated.pop('on_behalf_of', None)
        customer = get_user_model().objects.get(pk=validated.pop('_customer_id'))
        route, category = validated['route'], validated['cargo_category']
        tonnes = float(validated['total_weight_kg']) / 1000
        booking = BookingRequest.objects.create(
            customer=customer, created_by=user, status='draft',
            origin=route.origin, destination=route.destination,
            quoted_cost=route.quote(tonnes, category), quoted_transit_hours=route.transit_hours,
            quoted_avg_delay_hours=route.avg_delay_hours, **validated)
        submit_booking(booking, user)
        return booking


class ApproveSerializer(serializers.Serializer):
    route = serializers.PrimaryKeyRelatedField(queryset=RouteOption.objects.filter(is_active=True), required=False)
    dispatch_at = serializers.DateTimeField(required=False)
    confirmed_cost = serializers.DecimalField(max_digits=12, decimal_places=2, required=False,
                                              min_value=Decimal('1'))
    message = serializers.CharField(required=False, allow_blank=True, default='')


class RejectSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=REJECTION_CATEGORIES)
    message = serializers.CharField(min_length=10)
