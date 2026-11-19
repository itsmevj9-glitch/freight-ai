from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .messaging_serializers import (AnnouncementSerializer, ConversationSerializer, MessageSerializer,
                                    SendMessageSerializer, StartConversationSerializer)
from .messaging_services import (create_conversation, mark_read, post_message, role_of, send_announcement,
                                 set_status, unread_total)
from .models import Conversation, Message
from .permissions import IsAdminRole
from .throttles import MessageThrottle


class ConversationViewSet(viewsets.ModelViewSet):
    serializer_class = ConversationSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'head', 'options']       # conversations are never edited or deleted

    def get_queryset(self):
        user = self.request.user
        mine = role_of(user)
        msgs = Message.objects.filter(conversation=OuterRef('pk'))
        unread = (msgs.filter(is_read=False).exclude(sender_role=mine)
                  .order_by().values('conversation').annotate(c=Count('id')).values('c'))
        last = msgs.order_by('-id')
        # subqueries, not joins, so the outer query needs no GROUP BY (safe on MySQL strict mode)
        qs = (Conversation.objects.select_related('customer', 'booking', 'shipment')
              .annotate(unread_count=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0)),
                        last_body=Subquery(last.values('body')[:1]),
                        last_sender_role=Subquery(last.values('sender_role')[:1])))
        if mine == 'customer':
            return qs.filter(customer=user)
        if self.action == 'list':
            p = self.request.query_params
            if p.get('status') in ('open', 'resolved'):
                qs = qs.filter(status=p['status'])
            if p.get('unread') == '1':
                qs = qs.filter(unread_count__gt=0)
            if p.get('q'):
                qs = qs.filter(Q(subject__icontains=p['q']) | Q(customer__username__icontains=p['q']))
        return qs

    def get_throttles(self):
        # limit writes only: reading and polling must never be throttled
        if self.action == 'create' or (self.action == 'messages' and self.request.method == 'POST'):
            return [MessageThrottle()]
        return super().get_throttles()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['detail'] = self.action in ('retrieve', 'create', 'resolve', 'reopen')
        return ctx

    def create(self, request, *args, **kwargs):
        data = StartConversationSerializer(data=request.data, context={'request': request})
        data.is_valid(raise_exception=True)
        v = data.validated_data
        conv = create_conversation(request.user, v.get('subject'), v['topic'], v['message'],
                                   booking=v.get('booking_obj'), shipment=v.get('shipment_obj'))
        return Response(self.get_serializer(self.get_queryset().get(pk=conv.pk)).data, status=201)

    @action(detail=True, methods=['get', 'post'], url_path='messages')
    def messages(self, request, pk=None):
        conv = self.get_object()
        if request.method == 'GET':
            # polling: only messages newer than the last one the page already has
            after = int(request.query_params.get('after') or 0)
            qs = conv.messages.select_related('sender').filter(id__gt=after)
            return Response(MessageSerializer(qs, many=True, context={'request': request}).data)
        data = SendMessageSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        msg = post_message(conv, request.user, data.validated_data['body'])
        return Response(MessageSerializer(msg, context={'request': request}).data, status=201)

    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        return Response({'marked': mark_read(self.get_object(), request.user)})

    @action(detail=True, methods=['post'], permission_classes=[IsAdminRole])
    def resolve(self, request, pk=None):
        set_status(self.get_object().pk, request.user, 'resolved')
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @action(detail=True, methods=['post'], permission_classes=[IsAdminRole])
    def reopen(self, request, pk=None):
        set_status(self.get_object().pk, request.user, 'open')
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @action(detail=False, methods=['get'], url_path='unread-count')
    def unread_count(self, request):
        return Response({'count': unread_total(request.user)})

    @action(detail=False, methods=['get'], permission_classes=[IsAdminRole])
    def summary(self, request):
        counts = dict(Conversation.objects.values_list('status').annotate(n=Count('id')))
        unread = (Conversation.objects.filter(messages__is_read=False, messages__sender_role='customer')
                  .distinct().count())
        return Response({'open': counts.get('open', 0), 'resolved': counts.get('resolved', 0), 'unread': unread})


class AnnouncementView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        data = AnnouncementSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        a, n = send_announcement(request.user, **data.validated_data)
        return Response({'id': a.pk, 'sent_to': n}, status=201)
