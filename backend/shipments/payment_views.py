from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Invoice, Payment, PaymentInstallment
from .payment_gateway import SIGNATURE_HEADER
from .payment_serializers import (CompleteRefundSerializer, InvoiceSerializer, OverrideSerializer, PayBankSerializer, PayOnlineSerializer,
                                  PaymentSerializer, RefundSerializer, RejectPaymentSerializer, SimulateSerializer,
                                  VerifySerializer)
from .payment_services import (allow_dispatch_unpaid, check_payments_due, complete_refund, handle_gateway_message, record_refund,
                               reject_payment, simulate_gateway, start_online_payment, submit_bank_payment,
                               summary_for, verify_payment)
from .permissions import IsAdminRole
from .throttles import PaymentThrottle


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = (Invoice.objects.select_related('customer', 'booking', 'shipment', 'dispatch_override_by')
              .prefetch_related('installments', 'payments__verified_by', 'payments__invoice__customer'))
        user = self.request.user
        if user.role != 'admin':
            return qs.filter(customer=user)
        if self.action == 'list':
            p = self.request.query_params
            if p.get('status'):
                qs = qs.filter(status=p['status'])
            if p.get('overdue') == '1':
                late = PaymentInstallment.objects.filter(invoice=OuterRef('pk'), due_at__lt=timezone.now(), paid_amount__lt=F('amount'))
                qs = qs.filter(status__in=['issued', 'partially_paid']).filter(Exists(late))
            if p.get('q'):
                qs = qs.filter(Q(number__icontains=p['q']) | Q(customer__username__icontains=p['q']))
        return qs

    def get_throttles(self):
        return [PaymentThrottle()] if self.action in ('pay_bank', 'pay_online') else super().get_throttles()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['detail'] = self.action in ('retrieve', 'pay_bank', 'pay_online', 'allow_dispatch', 'refund')
        return ctx

    def _fresh(self, pk):
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    def list(self, request, *args, **kwargs):
        check_payments_due()
        return super().list(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        return Response(summary_for(request.user))

    @action(detail=True, methods=['post'], url_path='pay-bank')
    def pay_bank(self, request, pk=None):
        inv = self.get_object()
        d = PayBankSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        submit_bank_payment(inv.pk, request.user, **d.validated_data)
        return self._fresh(inv.pk)

    @action(detail=True, methods=['post'], url_path='pay-online')
    def pay_online(self, request, pk=None):
        inv = self.get_object()
        d = PayOnlineSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        payment = start_online_payment(inv.pk, request.user, d.validated_data.get('amount'))
        return Response(PaymentSerializer(payment, context=self.get_serializer_context()).data, status=201)

    @action(detail=True, methods=['post'], url_path='allow-dispatch', permission_classes=[IsAdminRole])
    def allow_dispatch(self, request, pk=None):
        inv = self.get_object()
        d = OverrideSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        allow_dispatch_unpaid(inv.pk, request.user, d.validated_data['reason'])
        return self._fresh(inv.pk)

    @action(detail=True, methods=['post'], permission_classes=[IsAdminRole])
    def refund(self, request, pk=None):
        inv = self.get_object()
        d = RefundSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        record_refund(inv.pk, request.user, **d.validated_data)
        return self._fresh(inv.pk)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Payment.objects.select_related('invoice__customer', 'verified_by')
        user = self.request.user
        if user.role != 'admin':
            return qs.filter(invoice__customer=user)
        if self.action == 'list' and self.request.query_params.get('status'):
            qs = qs.filter(status=self.request.query_params['status'])
        return qs

    def get_throttles(self):
        return [PaymentThrottle()] if self.action == 'simulate_gateway' else super().get_throttles()

    @action(detail=True, methods=['post'], permission_classes=[IsAdminRole])
    def verify(self, request, pk=None):
        p = self.get_object()
        d = VerifySerializer(data=request.data)
        d.is_valid(raise_exception=True)
        verify_payment(p.pk, request.user, **d.validated_data)
        return Response(self.get_serializer(self.get_queryset().get(pk=p.pk)).data)

    @action(detail=True, methods=['post'], permission_classes=[IsAdminRole])
    def reject(self, request, pk=None):
        p = self.get_object()
        d = RejectPaymentSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        reject_payment(p.pk, request.user, **d.validated_data)
        return Response(self.get_serializer(self.get_queryset().get(pk=p.pk)).data)

    @action(detail=True, methods=['post'], url_path='complete-refund', permission_classes=[IsAdminRole])
    def complete_refund(self, request, pk=None):
        p = self.get_object()
        d = CompleteRefundSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        complete_refund(p.pk, request.user, **d.validated_data)
        return Response(self.get_serializer(self.get_queryset().get(pk=p.pk)).data)

    @action(detail=True, methods=['post'], url_path='simulate-gateway')
    def simulate_gateway(self, request, pk=None):
        p = self.get_object()
        d = SimulateSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        simulate_gateway(p.pk, request.user, d.validated_data['outcome'], d.validated_data['reason'])
        return Response(self.get_serializer(self.get_queryset().get(pk=p.pk)).data)


class PaymentWebhookView(APIView):
    """Where the payment gateway reports results. No login: the signature is the proof."""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        raw = request.body                                  # the exact bytes the signature was made over
        status, result = handle_gateway_message(raw, request.headers.get(SIGNATURE_HEADER, ''))
        return Response({'result': result}, status=status)
