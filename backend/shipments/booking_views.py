from datetime import date

from django.db.models import Count, Q
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .booking_serializers import (
    ApproveSerializer,
    BookingRequestSerializer,
    CargoCategorySerializer,
    RejectSerializer,
)
from .booking_services import (
    approve_booking,
    cancel_booking,
    reject_booking,
    search_routes,
)
from .models import REJECTION_CATEGORIES, BookingRequest, CargoCategory, RouteOption
from .permissions import IsAdminRole


class CargoCategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CargoCategory.objects.filter(is_active=True)
    serializer_class = CargoCategorySerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None


class RouteNetworkView(APIView):
    """Which destinations can be reached from each origin (drives the dropdowns)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        network = {}
        for o, d in (
            RouteOption.objects.filter(is_active=True)
            .values_list("origin", "destination")
            .distinct()
        ):
            network.setdefault(o, set()).add(d)
        return Response(
            {"network": {o: sorted(ds) for o, ds in sorted(network.items())}}
        )


class RouteSearchView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        q = request.query_params
        try:
            category = CargoCategory.objects.get(
                pk=int(q.get("cargo_category", "")), is_active=True
            )
            tonnes = float(q.get("weight_kg", "")) / 1000
            day = date.fromisoformat(q.get("dispatch_date", ""))
        except (ValueError, CargoCategory.DoesNotExist):
            return Response(
                {
                    "detail": "Choose a cargo category, a weight and a dispatch date first."
                },
                status=400,
            )
        origin, destination = (
            q.get("origin", "").strip(),
            q.get("destination", "").strip(),
        )
        if (
            not origin
            or not destination
            or origin.lower() == destination.lower()
            or tonnes <= 0
        ):
            return Response(
                {
                    "detail": "Origin and destination must be different and the weight above zero."
                },
                status=400,
            )
        result = search_routes(origin, destination, category, tonnes, day)
        result["disclaimer"] = (
            "Prices, times, delays and capacity come from sample data. They are "
            "estimates, not live availability or a confirmed booking."
        )
        return Response(result)


class BookingRequestViewSet(viewsets.ModelViewSet):
    serializer_class = BookingRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = [
        "get",
        "post",
        "head",
        "options",
    ]  # nobody edits or deletes a request

    def get_queryset(self):
        qs = BookingRequest.objects.select_related(
            "customer",
            "created_by",
            "decided_by",
            "cargo_category",
            "route",
            "shipment",
        ).prefetch_related("events__actor", "route__disruptions")
        user = self.request.user
        if user.role != "admin":
            return qs.filter(customer=user)
        if self.action == "list":
            status = self.request.query_params.get("status")
            if status:
                qs = qs.filter(status=status)
            term = self.request.query_params.get("q")
            if term:
                qs = qs.filter(
                    Q(reference__icontains=term)
                    | Q(customer__username__icontains=term)
                    | Q(origin__icontains=term)
                    | Q(destination__icontains=term)
                )
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["detail"] = self.action in (
            "retrieve",
            "approve",
            "reject",
            "cancel",
            "create",
        )
        return ctx

    def _fresh(self, pk):
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        booking = self.get_object()
        return self._fresh(cancel_booking(booking.pk, request.user))

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def approve(self, request, pk=None):
        booking = self.get_object()
        data = ApproveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._fresh(
            approve_booking(booking.pk, request.user, **data.validated_data)
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def reject(self, request, pk=None):
        booking = self.get_object()
        data = RejectSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._fresh(
            reject_booking(booking.pk, request.user, **data.validated_data)
        )

    @action(detail=False, methods=["get"], permission_classes=[IsAdminRole])
    def summary(self, request):
        counts = dict(
            BookingRequest.objects.values_list("status").annotate(n=Count("id"))
        )
        return Response(
            {
                "counts": {
                    s: counts.get(s, 0) for s, _ in BookingRequest.STATUS_CHOICES
                },
                "rejection_categories": [
                    {"value": v, "label": l} for v, l in REJECTION_CATEGORIES
                ],
            }
        )
