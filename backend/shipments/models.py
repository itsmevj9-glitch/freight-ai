from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------- shipments
class Shipment(models.Model):
    STATUS_CHOICES = [
        ('booked', 'Booked'),
        ('dispatched', 'Dispatched'),
        ('in_transit', 'In Transit'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]
    CARGO_CHOICES = [
        ('general', 'General'), ('perishable', 'Perishable'),
        ('fragile', 'Fragile'), ('hazardous', 'Hazardous'),
        ('bulk', 'Bulk'),
    ]

    shipment_id = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='shipments')
    # NEW: an operational shipment is created from an approved booking request
    booking = models.OneToOneField('BookingRequest', null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='shipment')
    route = models.ForeignKey('RouteOption', null=True, blank=True,
                              on_delete=models.SET_NULL, related_name='shipments')
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    cargo_type = models.CharField(max_length=20, choices=CARGO_CHOICES, default='general')
    weight_kg = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    planned_transit_hours = models.PositiveIntegerField(default=48)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='booked')
    created_at = models.DateTimeField(auto_now_add=True)
    # Confirmed operational information (set by administrators), kept apart from ML predictions
    estimated_arrival = models.DateTimeField(null=True, blank=True)
    actual_arrival = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.shipment_id:
            self.shipment_id = f"FRT-{timezone.now().year}-{self.pk:05d}"
            super().save(update_fields=['shipment_id'])

    @property
    def is_overdue(self):
        return self.status not in ('delivered', 'cancelled') and any(m.is_overdue for m in self.milestones.all())

    @property
    def scheduled_arrival(self):
        """The original plan: when the final 'Delivered' milestone was first expected."""
        ms = list(self.milestones.all())
        return ms[-1].expected_at if ms else None

    @property
    def latest_estimate(self):
        """Latest confirmed arrival estimate: an administrator's revision, otherwise the plan."""
        return self.estimated_arrival or self.scheduled_arrival

    @property
    def actual_delay_hours(self):
        if self.actual_arrival and self.scheduled_arrival:
            return round((self.actual_arrival - self.scheduled_arrival).total_seconds() / 3600, 1)
        return None

    def __str__(self):
        return self.shipment_id or f"Shipment {self.pk}"


class Milestone(models.Model):
    """One step of a shipment's journey.

    `name` is the coarse lifecycle phase (booked / dispatched / in_transit / delivered) and drives
    Shipment.status. `code` and `title` describe the detailed freight event. Older shipments have
    blank code and title and keep working: the title falls back to the phase name.
    """
    NAME_CHOICES = [c for c in Shipment.STATUS_CHOICES if c[0] != 'cancelled']

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='milestones')
    name = models.CharField(max_length=20, choices=NAME_CHOICES)
    code = models.CharField(max_length=40, blank=True, default='')
    title = models.CharField(max_length=120, blank=True, default='')
    sequence = models.PositiveSmallIntegerField()
    location = models.CharField(max_length=120, blank=True, default='')
    expected_at = models.DateTimeField()                           # the original plan, never rewritten
    revised_expected_at = models.DateTimeField(null=True, blank=True)   # set when a delay is reported
    started_at = models.DateTimeField(null=True, blank=True)
    actual_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL)
    overdue_notified = models.BooleanField(default=False)

    class Meta:
        ordering = ['sequence']

    @property
    def display_title(self):
        return self.title or self.get_name_display()

    @property
    def effective_expected(self):
        return self.revised_expected_at or self.expected_at

    @property
    def delay_hours(self):
        """Actual minus the ORIGINAL plan. Positive means late."""
        if self.actual_at:
            return round((self.actual_at - self.expected_at).total_seconds() / 3600, 1)
        return None

    @property
    def is_overdue(self):
        return self.actual_at is None and self.shipment.status != 'cancelled' and self.effective_expected < timezone.now()

    @property
    def state(self):
        if self.actual_at:
            return 'completed'
        if self.shipment.status == 'cancelled':
            return 'cancelled'
        if self.is_overdue:
            return 'delayed'
        return 'in_progress' if self.started_at else 'upcoming'


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    shipment = models.ForeignKey(Shipment, null=True, blank=True, on_delete=models.CASCADE)
    # NEW: link to a booking, a category for the event, and a key that stops duplicates
    booking = models.ForeignKey('BookingRequest', null=True, blank=True, on_delete=models.CASCADE)
    conversation = models.ForeignKey('Conversation', null=True, blank=True, on_delete=models.CASCADE)
    invoice = models.ForeignKey('Invoice', null=True, blank=True, on_delete=models.CASCADE)
    kind = models.CharField(max_length=30, blank=True, default='')
    dedupe_key = models.CharField(max_length=120, blank=True, default='', db_index=True)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class Prediction(models.Model):
    RISK_CHOICES = [('low', 'Low'), ('medium', 'Medium'), ('high', 'High')]

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='predictions')
    stage = models.PositiveSmallIntegerField()
    delay_probability = models.FloatField()
    risk_level = models.CharField(max_length=10, choices=RISK_CHOICES)
    lag_hours = models.FloatField(default=0)
    predicted_delay_hours = models.FloatField(null=True, blank=True)
    factors = models.JSONField(default=list, blank=True)
    model_name = models.CharField(max_length=50)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('shipment', 'stage')
        ordering = ['-stage']


# ------------------------------------------------- catalogue (configurable)
class CargoCategory(models.Model):
    """What the customer picks visually. Editable in Django admin, nothing is hard-coded."""
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    summary = models.CharField(max_length=255)                 # plain-language explanation
    examples = models.CharField(max_length=255, blank=True)
    handling_notes = models.CharField(max_length=255, blank=True)
    ml_cargo_type = models.CharField(max_length=20, choices=Shipment.CARGO_CHOICES, default='general')
    quantity_unit = models.CharField(max_length=30, default='packages')
    quantity_help = models.CharField(max_length=255, blank=True)
    show_volume = models.BooleanField(default=False)
    handling_options = models.JSONField(default=list, blank=True)   # list of strings
    rate_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal('1.00'))
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'name']
        verbose_name_plural = 'cargo categories'

    def __str__(self):
        return self.name


class RouteOption(models.Model):
    """A freight service on a corridor. Sample data unless you load real timetables."""
    SERVICE_CHOICES = [('express', 'Express freight'), ('standard', 'Standard freight')]

    name = models.CharField(max_length=120, unique=True)
    service_type = models.CharField(max_length=20, choices=SERVICE_CHOICES, default='standard')
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    via = models.CharField(max_length=255, blank=True, help_text='Intermediate stops, comma separated')
    transfer_stops = models.CharField(max_length=255, blank=True,
                                      help_text='Stops (from the list above) where cargo is unloaded or transferred')
    distance_km = models.FloatField(default=0)
    transit_hours = models.PositiveIntegerField()
    avg_delay_hours = models.FloatField(default=0, help_text='Historical average delay (sample data)')
    rate_per_tonne = models.DecimalField(max_digits=10, decimal_places=2)
    fixed_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    weekly_capacity_tonnes = models.PositiveIntegerField(default=500)
    max_weight_tonnes = models.PositiveIntegerField(default=60)
    allowed_categories = models.ManyToManyField(CargoCategory, blank=True, related_name='routes',
                                                help_text='Leave empty to accept every category')
    restrictions = models.TextField(blank=True, help_text='One restriction per line')
    is_active = models.BooleanField(default=True)
    is_simulated = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=['origin', 'destination'])]

    def quote(self, tonnes, category=None):
        mult = category.rate_multiplier if category else Decimal('1')
        total = self.fixed_charge + self.rate_per_tonne * Decimal(str(tonnes)) * mult
        return total.quantize(Decimal('0.01'))

    @property
    def via_list(self):
        return [v.strip() for v in self.via.split(',') if v.strip()]

    @property
    def transfer_list(self):
        return [v.strip() for v in self.transfer_stops.split(',') if v.strip()]

    def __str__(self):
        return self.name


class RouteDisruption(models.Model):
    """Simulated service disruption / maintenance block for a route."""
    route = models.ForeignKey(RouteOption, on_delete=models.CASCADE, related_name='disruptions')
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
    ('insufficient_capacity', 'Insufficient freight capacity'),
    ('route_unavailable', 'Route unavailable for the requested date'),
    ('cargo_restrictions', 'Cargo restrictions or unsuitable handling facilities'),
    ('track_maintenance', 'Track maintenance or service disruption'),
    ('scheduling_conflict', 'Scheduling or operational conflict'),
    ('incomplete_information', 'Incomplete or invalid booking information'),
    ('other', 'Other operational reason'),
]


class BookingRequest(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'), ('pending', 'Pending approval'), ('approved', 'Approved'),
        ('rejected', 'Rejected'), ('cancelled', 'Cancelled'),
    ]

    reference = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name='booking_requests')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='bookings_created')
    cargo_category = models.ForeignKey(CargoCategory, on_delete=models.PROTECT, related_name='bookings')
    cargo_description = models.TextField()
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total_weight_kg = models.DecimalField(max_digits=12, decimal_places=2,
                                          validators=[MinValueValidator(Decimal('0.01'))])
    volume_m3 = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    route = models.ForeignKey(RouteOption, null=True, blank=True, on_delete=models.PROTECT,
                              related_name='bookings')
    preferred_dispatch_date = models.DateField()
    special_handling = models.JSONField(default=list, blank=True)
    additional_instructions = models.TextField(blank=True)

    # snapshot of the quote the customer saw (estimates, not confirmed prices)
    quoted_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quoted_transit_hours = models.PositiveIntegerField(default=0)
    quoted_avg_delay_hours = models.FloatField(default=0)

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='draft')
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='bookings_decided')
    decision_category = models.CharField(max_length=30, choices=REJECTION_CATEGORIES, blank=True)
    decision_message = models.TextField(blank=True)
    confirmed_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    revised_from = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='revisions')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['customer', 'status']),
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.reference:
            self.reference = f"BKG-{timezone.now().year}-{self.pk:05d}"
            super().save(update_fields=['reference'])

    def __str__(self):
        return self.reference or f"Booking {self.pk}"


class BookingEvent(models.Model):
    """Audit trail of everything that happened to a booking."""
    ACTION_CHOICES = [('submitted', 'Submitted'), ('approved', 'Approved'),
                      ('rejected', 'Rejected'), ('cancelled', 'Cancelled')]

    booking = models.ForeignKey(BookingRequest, on_delete=models.CASCADE, related_name='events')
    action = models.CharField(max_length=12, choices=ACTION_CHOICES)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    category = models.CharField(max_length=30, blank=True)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


# ------------------------------------------------------- tracking records
class TrackingUpdate(models.Model):
    """Official operational updates and the audit trail. Only administrators create these;
    customers can read them but never change them."""
    KIND_CHOICES = [('started', 'Started'), ('completed', 'Completed'), ('note', 'Progress note'),
                    ('delay', 'Delay reported'), ('eta_change', 'Arrival estimate changed'),
                    ('resolved', 'Issue resolved'), ('cancelled', 'Order cancelled')]

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='updates')
    milestone = models.ForeignKey(Milestone, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name='updates')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    message = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    occurred_at = models.DateTimeField()                      # when it really happened
    delay_hours = models.FloatField(null=True, blank=True)
    old_eta = models.DateTimeField(null=True, blank=True)
    new_eta = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['occurred_at', 'id']
        indexes = [models.Index(fields=['shipment', 'occurred_at'])]


class OperationalException(models.Model):
    """A problem during transport. Kept separate from the booking approval, which never changes."""
    CATEGORY_CHOICES = [('delay', 'Operational delay'), ('weather', 'Weather'), ('congestion', 'Congestion'),
                        ('equipment', 'Equipment or wagon problem'), ('track_maintenance', 'Track maintenance'),
                        ('documentation', 'Documentation or inspection'), ('other', 'Other')]

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='exceptions')
    milestone = models.ForeignKey(Milestone, null=True, blank=True, on_delete=models.SET_NULL)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    description = models.TextField()
    delay_hours = models.FloatField(null=True, blank=True)
    is_resolved = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


# ------------------------------------------------------------- messaging
class Conversation(models.Model):
    """A support thread between one customer and the administrators."""
    TOPIC_CHOICES = [
        ('booking', 'A question about my booking'),
        ('cargo', 'Cargo requirements or handling'),
        ('route_price', 'Routes, prices or charges'),
        ('shipment_progress', 'Where is my shipment?'),
        ('issue', 'Report a problem'),
        ('delay', 'A delay or a new arrival time'),
        ('general', 'Something else'),
    ]
    STATUS_CHOICES = [('open', 'Open'), ('resolved', 'Resolved')]

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='conversations')
    subject = models.CharField(max_length=150)
    topic = models.CharField(max_length=20, choices=TOPIC_CHOICES, default='general')
    booking = models.ForeignKey(BookingRequest, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='conversations')
    shipment = models.ForeignKey(Shipment, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name='conversations')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='open')
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-last_message_at']
        indexes = [models.Index(fields=['status', 'last_message_at']),
                   models.Index(fields=['customer', 'last_message_at'])]

    def __str__(self):
        return f'{self.subject} ({self.customer})'


class Message(models.Model):
    """One chat message. `is_read` means the other side has read it."""
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    sender_role = models.CharField(max_length=10)          # 'customer' or 'admin', fixed at send time
    body = models.TextField(max_length=2000)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        indexes = [models.Index(fields=['conversation', 'id']),
                   models.Index(fields=['sender_role', 'is_read'])]


class Announcement(models.Model):
    """A message from the administrators to every customer. Customers see it in their notifications."""
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=1000)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


# ------------------------------------------------------------- payments
class Invoice(models.Model):
    """The bill for an approved booking. Amounts are in rupees. Only verified money counts as paid."""
    STATUS_CHOICES = [('issued', 'Issued'), ('partially_paid', 'Partially paid'), ('paid', 'Paid'), ('cancelled', 'Cancelled')]

    number = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    booking = models.OneToOneField(BookingRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='invoice')
    shipment = models.OneToOneField(Shipment, null=True, blank=True, on_delete=models.SET_NULL, related_name='invoice')
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='invoices')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)     # verified payments minus refunds
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='issued')
    issued_at = models.DateTimeField(default=timezone.now)
    # An administrator may allow dispatch before full payment (for example a trusted account). It is always recorded.
    dispatch_override_reason = models.TextField(blank=True)
    dispatch_override_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    dispatch_override_at = models.DateTimeField(null=True, blank=True)
    # set when the customer cancels the order
    cancelled_at = models.DateTimeField(null=True, blank=True)
    retained_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)    # the token that was not refunded

    class Meta:
        ordering = ['-issued_at']
        indexes = [models.Index(fields=['customer', 'status']), models.Index(fields=['status', 'issued_at'])]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"INV-{timezone.now().year}-{self.pk:05d}"
            super().save(update_fields=['number'])

    @property
    def balance_due(self):
        if self.status == 'cancelled':
            return Decimal('0.00')
        return max(self.total - self.amount_paid, Decimal('0.00'))

    @property
    def token_amount(self):
        first = next(iter(self.installments.all()), None)
        return first.amount if first else Decimal('0.00')

    @property
    def dispatch_allowed(self):
        return self.status == 'paid' or self.dispatch_override_at is not None

    @property
    def is_overdue(self):
        return self.status in ('issued', 'partially_paid') and any(i.is_overdue for i in self.installments.all())

    def __str__(self):
        return self.number or f'Invoice {self.pk}'


class PaymentInstallment(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='installments')
    sequence = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    due_at = models.DateTimeField()

    class Meta:
        ordering = ['sequence']
        indexes = [models.Index(fields=['due_at'])]

    @property
    def remaining(self):
        return max(self.amount - self.paid_amount, Decimal('0.00'))

    @property
    def state(self):
        return 'paid' if self.paid_amount >= self.amount else 'partial' if self.paid_amount > 0 else 'unpaid'

    @property
    def is_overdue(self):
        return self.state != 'paid' and self.due_at < timezone.now()


class Payment(models.Model):
    """One attempt or record of money moving. Customers create them; only verified ones count."""
    METHOD_CHOICES = [('bank_transfer', 'Bank transfer (NEFT, RTGS or IMPS)'), ('online', 'Online payment')]
    KIND_CHOICES = [('payment', 'Payment'), ('refund', 'Refund')]
    STATUS_CHOICES = [('initiated', 'Started'), ('pending_verification', 'Waiting for verification'),
                      ('verified', 'Verified'), ('rejected', 'Rejected'), ('failed', 'Failed'),
                      ('refund_due', 'Refund to be paid')]

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='payments')
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, default='payment')
    method = models.CharField(max_length=14, choices=METHOD_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    claimed_amount = models.DecimalField(max_digits=12, decimal_places=2)             # what the customer says or the order asks
    verified_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)   # what was really received
    reference = models.CharField(max_length=64, blank=True, db_index=True)            # bank reference (UTR) or gateway payment id
    paid_on = models.DateField(null=True, blank=True)
    customer_note = models.TextField(blank=True)
    admin_note = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    gateway_order_id = models.CharField(max_length=64, blank=True, db_index=True)
    receipt_number = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    submitted_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-submitted_at']
        indexes = [models.Index(fields=['status', 'submitted_at']), models.Index(fields=['invoice', 'status'])]

    def __str__(self):
        return f'{self.get_kind_display()} {self.pk} ({self.status})'


class PaymentEvent(models.Model):
    """Every message received from the payment gateway, kept for audit. The unique id makes replays harmless."""
    event_id = models.CharField(max_length=80, unique=True)
    payload = models.TextField()
    result = models.CharField(max_length=30, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-received_at']
