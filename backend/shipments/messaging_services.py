"""Rules for customer-administrator messaging. Views and serializers stay thin."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Announcement, Conversation, Message, Notification

MAX_BODY = 2000


def role_of(user):
    return 'admin' if user.role == 'admin' else 'customer'


def clean_body(body):
    body = (body or '').strip()
    if not body:
        raise ValidationError({'body': 'Write a message first.'})
    if len(body) > MAX_BODY:
        raise ValidationError({'body': f'Messages can be up to {MAX_BODY} characters.'})
    return body


def _notify_once(user, conversation, kind, text):
    """One unread alert per conversation. Further messages in the same burst do not add more."""
    if Notification.objects.filter(user=user, conversation=conversation, kind=kind, is_read=False).exists():
        return None
    return Notification.objects.create(user=user, conversation=conversation, kind=kind, message=text[:255])


@transaction.atomic
def post_message(conversation, sender, body):
    body = clean_body(body)
    role = role_of(sender)
    if role == 'customer' and conversation.customer_id != sender.pk:
        raise PermissionDenied('This is not your conversation.')
    msg = Message.objects.create(conversation=conversation, sender=sender, sender_role=role, body=body)
    conversation.last_message_at = msg.created_at
    update = ['last_message_at']
    if role == 'customer' and conversation.status == 'resolved':          # a new question reopens it
        conversation.status, conversation.resolved_by, conversation.resolved_at = 'open', None, None
        update += ['status', 'resolved_by', 'resolved_at']
    conversation.save(update_fields=update)

    if role == 'admin':
        _notify_once(conversation.customer, conversation, 'admin_reply',
                     f'Support replied: {conversation.subject}')
    else:
        for admin in get_user_model().objects.filter(role='admin'):
            _notify_once(admin, conversation, 'new_message',
                         f'New message from {conversation.customer.username}: {conversation.subject}')
    return msg


@transaction.atomic
def create_conversation(customer, subject, topic, body, booking=None, shipment=None):
    if role_of(customer) != 'customer':
        raise PermissionDenied('Administrators reply to customers. They do not start support conversations.')
    body = clean_body(body)
    subject = (subject or '').strip() or dict(Conversation.TOPIC_CHOICES).get(topic, 'Question')
    conv = Conversation.objects.create(customer=customer, subject=subject[:150], topic=topic,
                                       booking=booking, shipment=shipment)
    post_message(conv, customer, body)
    return conv


@transaction.atomic
def mark_read(conversation, user):
    """Mark the OTHER side's messages as read, and clear this user's alerts for the conversation."""
    mine = role_of(user)
    n = (Message.objects.filter(conversation=conversation, is_read=False).exclude(sender_role=mine)
         .update(is_read=True))
    Notification.objects.filter(user=user, conversation=conversation, is_read=False).update(is_read=True)
    return n


@transaction.atomic
def set_status(conversation_id, admin, status):
    conv = Conversation.objects.select_for_update().get(pk=conversation_id)
    if status == 'resolved':
        if conv.status == 'resolved':
            raise ValidationError({'detail': 'This conversation is already resolved.'})
        conv.status, conv.resolved_by, conv.resolved_at = 'resolved', admin, timezone.now()
    else:
        if conv.status == 'open':
            raise ValidationError({'detail': 'This conversation is already open.'})
        conv.status, conv.resolved_by, conv.resolved_at = 'open', None, None
    conv.save(update_fields=['status', 'resolved_by', 'resolved_at'])
    return conv.pk


def unread_total(user):
    """Messages waiting for this user, used for the navbar badge."""
    qs = Message.objects.filter(is_read=False).exclude(sender_role=role_of(user))
    if role_of(user) == 'customer':
        qs = qs.filter(conversation__customer=user)
    return qs.count()


@transaction.atomic
def send_announcement(admin, title, body):
    title, body = (title or '').strip(), (body or '').strip()
    if len(title) < 3:
        raise ValidationError({'title': 'Give the announcement a title.'})
    if len(body) < 10:
        raise ValidationError({'body': 'Write the announcement (at least 10 characters).'})
    a = Announcement.objects.create(title=title[:120], body=body[:1000], created_by=admin)
    customers = get_user_model().objects.filter(role='customer', is_active=True)
    text = f'Announcement: {a.title}. {a.body}'[:255]
    Notification.objects.bulk_create([Notification(user=u, kind='announcement', message=text,
                                                   dedupe_key=f'announcement-{a.pk}') for u in customers])
    return a, customers.count()
