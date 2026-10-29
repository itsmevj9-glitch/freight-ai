from rest_framework import serializers

from .messaging_services import MAX_BODY, role_of
from .models import BookingRequest, Conversation, Message, Shipment


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ['id', 'sender_role', 'sender_name', 'is_mine', 'body', 'is_read', 'created_at']

    def get_is_mine(self, obj):
        return obj.sender_id == self.context['request'].user.pk

    def get_sender_name(self, obj):
        # customers see "Support team"; administrators see who actually wrote it
        if obj.sender_role == 'customer':
            return obj.sender.username if obj.sender else 'Customer'
        if role_of(self.context['request'].user) == 'admin' and obj.sender:
            return f'{obj.sender.username} (support)'
        return 'Support team'


class ConversationSerializer(serializers.ModelSerializer):
    topic_label = serializers.CharField(source='get_topic_display', read_only=True)
    customer_name = serializers.CharField(source='customer.username', read_only=True)
    booking_reference = serializers.CharField(source='booking.reference', read_only=True, default=None)
    shipment_reference = serializers.CharField(source='shipment.shipment_id', read_only=True, default=None)
    # annotated by the view (messages from the other side that this user has not read)
    unread_count = serializers.IntegerField(read_only=True, default=0)
    last_body = serializers.CharField(read_only=True, default='')
    last_sender_role = serializers.CharField(read_only=True, default='')
    messages = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ['id', 'subject', 'topic', 'topic_label', 'status', 'customer_name', 'booking',
                  'booking_reference', 'shipment', 'shipment_reference', 'created_at', 'last_message_at',
                  'resolved_at', 'unread_count', 'last_body', 'last_sender_role', 'messages']

    def get_messages(self, obj):
        if not self.context.get('detail'):
            return []
        return MessageSerializer(obj.messages.select_related('sender'), many=True, context=self.context).data


class StartConversationSerializer(serializers.Serializer):
    topic = serializers.ChoiceField(choices=Conversation.TOPIC_CHOICES, default='general')
    subject = serializers.CharField(required=False, allow_blank=True, max_length=150)
    message = serializers.CharField(max_length=MAX_BODY)
    booking = serializers.IntegerField(required=False, allow_null=True)
    shipment = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, data):
        user = self.context['request'].user
        if data.get('booking'):
            data['booking_obj'] = BookingRequest.objects.filter(pk=data['booking'], customer=user).first()
            if not data['booking_obj']:
                raise serializers.ValidationError({'booking': 'That booking is not yours.'})
        if data.get('shipment'):
            data['shipment_obj'] = Shipment.objects.filter(pk=data['shipment'], customer=user).first()
            if not data['shipment_obj']:
                raise serializers.ValidationError({'shipment': 'That shipment is not yours.'})
        return data


class SendMessageSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=MAX_BODY, trim_whitespace=True)


class AnnouncementSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    body = serializers.CharField(max_length=1000)
