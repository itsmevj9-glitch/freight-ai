from django.contrib import admin

from .models import (BookingEvent, BookingRequest, CargoCategory, Milestone, Notification,
                     OperationalException, Prediction, RouteDisruption, RouteOption, Shipment, TrackingUpdate,
                     Announcement, Conversation, Invoice, Message, Payment, PaymentEvent, PaymentInstallment)


@admin.register(CargoCategory)
class CargoCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'ml_cargo_type', 'quantity_unit', 'rate_multiplier', 'is_active', 'sort_order')
    list_editable = ('is_active', 'sort_order')
    prepopulated_fields = {'slug': ('name',)}


class DisruptionInline(admin.TabularInline):
    model = RouteDisruption
    extra = 0


@admin.register(RouteOption)
class RouteOptionAdmin(admin.ModelAdmin):
    list_display = ('name', 'service_type', 'origin', 'destination', 'transit_hours', 'avg_delay_hours',
                    'weekly_capacity_tonnes', 'is_active', 'is_simulated')
    list_filter = ('service_type', 'is_active', 'origin')
    filter_horizontal = ('allowed_categories',)
    inlines = [DisruptionInline]


class EventInline(admin.TabularInline):
    model = BookingEvent
    extra = 0
    can_delete = False
    readonly_fields = ('action', 'actor', 'category', 'message', 'created_at')


@admin.register(BookingRequest)
class BookingRequestAdmin(admin.ModelAdmin):
    list_display = ('reference', 'customer', 'origin', 'destination', 'status', 'submitted_at')
    list_filter = ('status',)
    search_fields = ('reference', 'customer__username')
    inlines = [EventInline]
    # approvals must go through the API so the audit trail and shipment are created
    readonly_fields = ('status', 'decided_by', 'decided_at', 'decision_category', 'decision_message',
                       'confirmed_cost')


class MilestoneInline(admin.TabularInline):
    model = Milestone
    extra = 0
    fields = ('sequence', 'title', 'name', 'location', 'expected_at', 'revised_expected_at', 'actual_at')
    readonly_fields = fields
    can_delete = False


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = ('shipment_id', 'customer', 'origin', 'destination', 'status', 'estimated_arrival', 'actual_arrival')
    list_filter = ('status',)
    search_fields = ('shipment_id', 'customer__username')
    inlines = [MilestoneInline]


@admin.register(TrackingUpdate)
class TrackingUpdateAdmin(admin.ModelAdmin):
    list_display = ('shipment', 'kind', 'occurred_at', 'created_by')
    list_filter = ('kind',)
    # the audit trail is read-only, even for administrators
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


admin.site.register(OperationalException)
admin.site.register(Milestone)
admin.site.register(Notification)
admin.site.register(Prediction)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    can_delete = False
    readonly_fields = ('sender', 'sender_role', 'body', 'is_read', 'created_at')


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('subject', 'customer', 'topic', 'status', 'last_message_at')
    list_filter = ('status', 'topic')
    search_fields = ('subject', 'customer__username')
    inlines = [MessageInline]


admin.site.register(Announcement)


class InstallmentInline(admin.TabularInline):
    model = PaymentInstallment
    extra = 0
    can_delete = False
    readonly_fields = ('sequence', 'label', 'amount', 'paid_amount', 'due_at')


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('number', 'customer', 'total', 'amount_paid', 'status', 'issued_at')
    list_filter = ('status',)
    search_fields = ('number', 'customer__username')
    inlines = [InstallmentInline]
    # money is only changed by recording and verifying payments, never by editing totals here
    readonly_fields = ('number', 'booking', 'shipment', 'customer', 'subtotal', 'tax_rate', 'tax_amount', 'total', 'amount_paid', 'status')


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'invoice', 'kind', 'method', 'status', 'claimed_amount', 'verified_amount', 'submitted_at')
    list_filter = ('status', 'method', 'kind')
    search_fields = ('reference', 'invoice__number')
    def has_change_permission(self, request, obj=None): return False        # verify or reject through the app so totals and alerts stay correct
    def has_delete_permission(self, request, obj=None): return False


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ('event_id', 'result', 'received_at')
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
