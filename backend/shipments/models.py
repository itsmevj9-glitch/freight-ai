from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------- shipments
class Shipment(models.Model):
    STATUS_CHOICES = [
        ("booked", "Booked"),
        ("dispatched", "Dispatched"),
        ("in_transit", "In Transit"),
        ("delivered", "Delivered"),
    ]
    CARGO_CHOICES = [
        ("general", "General"),
        ("perishable", "Perishable"),
        ("fragile", "Fragile"),
        ("hazardous", "Hazardous"),
        ("bulk", "Bulk"),
    ]

    shipment_id = models.CharField(
        max_length=20, unique=True, null=True, blank=True, editable=False
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shipments"
    )
    # NEW: an operational shipment is created from an approved booking request
    booking = models.OneToOneField(
        "BookingRequest",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="shipment",
    )
    route = models.ForeignKey(
        "RouteOption",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="shipments",
    )
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    cargo_type = models.CharField(
        max_length=20, choices=CARGO_CHOICES, default="general"
    )
    weight_kg = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    planned_transit_hours = models.PositiveIntegerField(default=48)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="booked")
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.shipment_id:
            self.shipment_id = f"FRT-{timezone.now().year}-{self.pk:05d}"
            super().save(update_fields=["shipment_id"])

    @property
    def is_overdue(self):
        return self.status != "delivered" and any(
            m.is_overdue for m in self.milestones.all()
        )

    def __str__(self):
        return self.shipment_id or f"Shipment {self.pk}"


class Milestone(models.Model):
    NAME_CHOICES = Shipment.STATUS_CHOICES

    shipment = models.ForeignKey(
        Shipment, on_delete=models.CASCADE, related_name="milestones"
    )
    name = models.CharField(max_length=20, choices=NAME_CHOICES)
    sequence = models.PositiveSmallIntegerField()
    expected_at = models.DateTimeField()
    actual_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    overdue_notified = models.BooleanField(default=False)

    class Meta:
        ordering = ["sequence"]

    @property
    def delay_hours(self):
        if self.actual_at:
            return round((self.actual_at - self.expected_at).total_seconds() / 3600, 1)
        return None

    @property
    def is_overdue(self):
        return self.actual_at is None and self.expected_at < timezone.now()


class Notification(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    shipment = models.ForeignKey(
        Shipment, null=True, blank=True, on_delete=models.CASCADE
    )
    # NEW: link to a booking, a category for the event, and a key that stops duplicates
    booking = models.ForeignKey(
        "BookingRequest", null=True, blank=True, on_delete=models.CASCADE
    )
    kind = models.CharField(max_length=30, blank=True, default="")
    dedupe_key = models.CharField(max_length=120, blank=True, default="", db_index=True)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Prediction(models.Model):
    RISK_CHOICES = [("low", "Low"), ("medium", "Medium"), ("high", "High")]

    shipment = models.ForeignKey(
        Shipment, on_delete=models.CASCADE, related_name="predictions"
    )
    stage = models.PositiveSmallIntegerField()
    delay_probability = models.FloatField()
    risk_level = models.CharField(max_length=10, choices=RISK_CHOICES)
    lag_hours = models.FloatField(default=0)
    model_name = models.CharField(max_length=50)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("shipment", "stage")
        ordering = ["-stage"]


# ------------------------------------------------- catalogue (configurable)
class CargoCategory(models.Model):
    """What the customer picks visually. Editable in Django admin, nothing is hard-coded."""

    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    summary = models.CharField(max_length=255)  # plain-language explanation
    examples = models.CharField(max_length=255, blank=True)
    handling_notes = models.CharField(max_length=255, blank=True)
    ml_cargo_type = models.CharField(
        max_length=20, choices=Shipment.CARGO_CHOICES, default="general"
    )
    quantity_unit = models.CharField(max_length=30, default="packages")
    quantity_help = models.CharField(max_length=255, blank=True)
    show_volume = models.BooleanField(default=False)
    handling_options = models.JSONField(default=list, blank=True)  # list of strings
    rate_multiplier = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal("1.00")
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "cargo categories"

    def __str__(self):
        return self.name


class RouteOption(models.Model):
    """A freight service on a corridor. Sample data unless you load real timetables."""

    SERVICE_CHOICES = [("express", "Express freight"), ("standard", "Standard freight")]

    name = models.CharField(max_length=120, unique=True)
    service_type = models.CharField(
        max_length=20, choices=SERVICE_CHOICES, default="standard"
    )
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    via = models.CharField(
        max_length=255, blank=True, help_text="Intermediate stops, comma separated"
    )
    distance_km = models.FloatField(default=0)
    transit_hours = models.PositiveIntegerField()
    avg_delay_hours = models.FloatField(
        default=0, help_text="Historical average delay (sample data)"
    )
    rate_per_tonne = models.DecimalField(max_digits=10, decimal_places=2)
    fixed_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    weekly_capacity_tonnes = models.PositiveIntegerField(default=500)
    max_weight_tonnes = models.PositiveIntegerField(default=60)
    allowed_categories = models.ManyToManyField(
        CargoCategory,
        blank=True,
        related_name="routes",
        help_text="Leave empty to accept every category",
    )
    restrictions = models.TextField(blank=True, help_text="One restriction per line")
    is_active = models.BooleanField(default=True)
    is_simulated = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["origin", "destination"])]

    def quote(self, tonnes, category=None):
        mult = category.rate_multiplier if category else Decimal("1")
        total = self.fixed_charge + self.rate_per_tonne * Decimal(str(tonnes)) * mult
        return total.quantize(Decimal("0.01"))

    @property
    def via_list(self):
        return [v.strip() for v in self.via.split(",") if v.strip()]

    def __str__(self):
        return self.name


class RouteDisruption(models.Model):
    """Simulated service disruption / maintenance block for a route."""

    route = models.ForeignKey(
        RouteOption, on_delete=models.CASCADE, related_name="disruptions"
    )
    title = models.CharField(max_length=120)
    reason = models.CharField(max_length=255, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    def covers(self, day):
        return self.is_active and self.start_date <= day <= self.end_date

    def __str__(self):
        return f"{self.route.name}: {self.title}"


# ----------------------------------------------------- booking requests
REJECTION_CATEGORIES = [
    ("insufficient_capacity", "Insufficient freight capacity"),
    ("route_unavailable", "Route unavailable for the requested date"),
    ("cargo_restrictions", "Cargo restrictions or unsuitable handling facilities"),
    ("track_maintenance", "Track maintenance or service disruption"),
    ("scheduling_conflict", "Scheduling or operational conflict"),
    ("incomplete_information", "Incomplete or invalid booking information"),
    ("other", "Other operational reason"),
]


class BookingRequest(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("pending", "Pending approval"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]

    reference = models.CharField(
        max_length=20, unique=True, null=True, blank=True, editable=False
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="booking_requests",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bookings_created",
    )
    cargo_category = models.ForeignKey(
        CargoCategory, on_delete=models.PROTECT, related_name="bookings"
    )
    cargo_description = models.TextField()
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total_weight_kg = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    volume_m3 = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    route = models.ForeignKey(
        RouteOption,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    preferred_dispatch_date = models.DateField()
    special_handling = models.JSONField(default=list, blank=True)
    additional_instructions = models.TextField(blank=True)

    # snapshot of the quote the customer saw (estimates, not confirmed prices)
    quoted_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quoted_transit_hours = models.PositiveIntegerField(default=0)
    quoted_avg_delay_hours = models.FloatField(default=0)

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="draft")
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bookings_decided",
    )
    decision_category = models.CharField(
        max_length=30, choices=REJECTION_CATEGORIES, blank=True
    )
    decision_message = models.TextField(blank=True)
    confirmed_cost = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    revised_from = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="revisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["customer", "status"]),
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.reference:
            self.reference = f"BKG-{timezone.now().year}-{self.pk:05d}"
            super().save(update_fields=["reference"])

    def __str__(self):
        return self.reference or f"Booking {self.pk}"


class BookingEvent(models.Model):
    """Audit trail of everything that happened to a booking."""

    ACTION_CHOICES = [
        ("submitted", "Submitted"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]

    booking = models.ForeignKey(
        BookingRequest, on_delete=models.CASCADE, related_name="events"
    )
    action = models.CharField(max_length=12, choices=ACTION_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    category = models.CharField(max_length=30, blank=True)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
