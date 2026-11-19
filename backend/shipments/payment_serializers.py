from rest_framework import serializers

from .models import Invoice, Payment, PaymentInstallment
from .payment_gateway import get_gateway
from .payment_services import REJECTION_CATEGORIES, bank_details, online_limit, pending_claims


class InstallmentSerializer(serializers.ModelSerializer):
    remaining = serializers.ReadOnlyField()
    state = serializers.ReadOnlyField()
    is_overdue = serializers.ReadOnlyField()

    class Meta:
        model = PaymentInstallment
        fields = ['id', 'sequence', 'label', 'amount', 'paid_amount', 'remaining', 'due_at', 'state', 'is_overdue']


class PaymentSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    method_label = serializers.CharField(source='get_method_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    invoice_number = serializers.CharField(source='invoice.number', read_only=True)
    customer_name = serializers.CharField(source='invoice.customer.username', read_only=True)
    verified_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ['id', 'invoice', 'invoice_number', 'customer_name', 'kind', 'kind_label', 'method', 'method_label',
                  'status', 'status_label', 'claimed_amount', 'verified_amount', 'reference', 'paid_on', 'customer_note',
                  'admin_note', 'rejection_reason', 'receipt_number', 'gateway_order_id', 'submitted_at', 'verified_at',
                  'verified_by_name']

    def get_verified_by_name(self, obj):
        if not obj.verified_by:
            return None
        # customers see "Accounts team", administrators see who it was
        return obj.verified_by.username if self.context['request'].user.role == 'admin' else 'Accounts team'


class InvoiceSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    customer_name = serializers.CharField(source='customer.username', read_only=True)
    booking_reference = serializers.CharField(source='booking.reference', read_only=True, default=None)
    shipment_reference = serializers.CharField(source='shipment.shipment_id', read_only=True, default=None)
    balance_due = serializers.ReadOnlyField()
    token_amount = serializers.ReadOnlyField()
    is_overdue = serializers.ReadOnlyField()
    dispatch_allowed = serializers.ReadOnlyField()
    installments = InstallmentSerializer(many=True, read_only=True)
    next_due = serializers.SerializerMethodField()
    payments = serializers.SerializerMethodField()
    pending_claimed = serializers.SerializerMethodField()
    bank_details = serializers.SerializerMethodField()
    online = serializers.SerializerMethodField()
    dispatch_override_by_name = serializers.CharField(source='dispatch_override_by.username', read_only=True, default=None)
    cancellation = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ['id', 'number', 'status', 'status_label', 'customer_name', 'booking', 'booking_reference', 'shipment',
                  'shipment_reference', 'subtotal', 'tax_rate', 'tax_amount', 'total', 'amount_paid', 'balance_due',
                  'currency', 'issued_at', 'is_overdue', 'dispatch_allowed', 'dispatch_override_reason', 'token_amount',
                  'cancelled_at', 'retained_amount', 'cancellation',
                  'dispatch_override_by_name', 'dispatch_override_at', 'installments', 'next_due', 'pending_claimed',
                  'payments', 'bank_details', 'online']

    def get_next_due(self, obj):
        i = next((x for x in obj.installments.all() if x.state != 'paid'), None)
        return {'label': i.label, 'amount': str(i.remaining), 'due_at': i.due_at, 'is_overdue': i.is_overdue} if i and obj.status in ('issued', 'partially_paid') else None

    def get_pending_claimed(self, obj):
        return sum((p.claimed_amount for p in obj.payments.all() if p.kind == 'payment' and p.status == 'pending_verification'), 0)

    def get_payments(self, obj):
        if not self.context.get('detail'):
            return []
        return PaymentSerializer(obj.payments.all(), many=True, context=self.context).data

    def get_cancellation(self, obj):
        """What cancelling would cost the customer right now, shown beside the bill."""
        if not self.context.get('detail') or obj.booking is None:
            return None
        from decimal import Decimal
        from .cancellation_services import cancellation_terms
        terms = cancellation_terms(obj.booking)
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in terms.items()} if terms else None

    def get_bank_details(self, obj):
        return bank_details() if self.context.get('detail') else None

    def get_online(self, obj):
        g = get_gateway()
        return {'enabled': g is not None, 'label': g.label if g else '', 'max_amount': online_limit()} if self.context.get('detail') else None


class PayBankSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    reference = serializers.CharField(max_length=64)
    paid_on = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)


class PayOnlineSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)


class VerifySerializer(serializers.Serializer):
    received_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    note = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)


class RejectPaymentSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=REJECTION_CATEGORIES)
    reason = serializers.CharField(max_length=1000)


class RefundSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    reason = serializers.CharField(max_length=1000)


class OverrideSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class SimulateSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=['success', 'failure'])
    reason = serializers.ChoiceField(choices=['card_declined', 'insufficient_funds'], required=False, default='card_declined')


class CompleteRefundSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64)
    note = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)
