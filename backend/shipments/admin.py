from django.contrib import admin

from .models import (
    BookingEvent,
    BookingRequest,
    CargoCategory,
    Milestone,
    Notification,
    Prediction,
    RouteDisruption,
    RouteOption,
    Shipment,
)


@admin.register(CargoCategory)
class CargoCategoryAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "slug",
        "ml_cargo_type",
        "quantity_unit",
        "rate_multiplier",
        "is_active",
        "sort_order",
    )
    list_editable = ("is_active", "sort_order")
    prepopulated_fields = {"slug": ("name",)}


class DisruptionInline(admin.TabularInline):
    model = RouteDisruption
    extra = 0


@admin.register(RouteOption)
class RouteOptionAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "service_type",
        "origin",
        "destination",
        "transit_hours",
        "avg_delay_hours",
        "weekly_capacity_tonnes",
        "is_active",
        "is_simulated",
    )
    list_filter = ("service_type", "is_active", "origin")
    filter_horizontal = ("allowed_categories",)
    inlines = [DisruptionInline]


class EventInline(admin.TabularInline):
    model = BookingEvent
    extra = 0
    can_delete = False
    readonly_fields = ("action", "actor", "category", "message", "created_at")


@admin.register(BookingRequest)
class BookingRequestAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "customer",
        "origin",
        "destination",
        "status",
        "submitted_at",
    )
    list_filter = ("status",)
    search_fields = ("reference", "customer__username")
    inlines = [EventInline]
    # approvals must go through the API so the audit trail and shipment are created
    readonly_fields = (
        "status",
        "decided_by",
        "decided_at",
        "decision_category",
        "decision_message",
        "confirmed_cost",
    )


admin.site.register(Shipment)
admin.site.register(Milestone)
admin.site.register(Notification)
admin.site.register(Prediction)
