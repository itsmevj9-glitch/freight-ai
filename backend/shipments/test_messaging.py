from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from .testing import BaseAPITestCase as APITestCase

from .models import (Announcement, BookingRequest, CargoCategory, Conversation, Message, Notification,
                     RouteOption, Shipment)

User = get_user_model()


class MessagingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_catalog', verbosity=0)
        cls.c1 = User.objects.create_user('c1', 'c1@x.com', 'Pass12345!')
        cls.c2 = User.objects.create_user('c2', 'c2@x.com', 'Pass12345!')
        cls.admin = User.objects.create_user('boss', 'b@x.com', 'Pass12345!', role='admin')
        cls.admin2 = User.objects.create_user('boss2', 'b2@x.com', 'Pass12345!', role='admin')

    def as_user(self, u):
        self.client.force_authenticate(u)

    def start(self, user=None, **kw):
        self.as_user(user or self.c1)
        body = dict(topic='delay', subject='Where is my rice?', message='Hello, any news on my load?')
        body.update(kw)
        return self.client.post('/api/conversations/', body, format='json')

    def send(self, cid, text, user):
        self.as_user(user)
        return self.client.post(f'/api/conversations/{cid}/messages/', {'body': text}, format='json')

    # ---- starting a conversation
    def test_customer_starts_conversation_with_first_message(self):
        r = self.start()
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual((d['status'], d['customer_name'], d['topic_label']), ('open', 'c1', 'A delay or a new arrival time'))
        self.assertEqual(len(d['messages']), 1)
        self.assertEqual(d['messages'][0]['sender_role'], 'customer')
        self.assertTrue(d['messages'][0]['is_mine'])

    def test_subject_defaults_to_the_topic(self):
        d = self.start(subject='', topic='cargo').json()
        self.assertEqual(d['subject'], 'Cargo requirements or handling')

    def test_validation(self):
        for body in (dict(message=''), dict(message='   '), dict(message='x' * 2001), dict(topic='nonsense')):
            self.assertEqual(self.start(**body).status_code, 400, body)
        self.assertEqual(Conversation.objects.count(), 0)

    def test_admin_cannot_start_a_conversation(self):
        self.assertEqual(self.start(self.admin).status_code, 403)

    def test_cannot_link_someone_elses_booking_or_shipment(self):
        c = CargoCategory.objects.get(slug='agri-grains')
        r = RouteOption.objects.get(origin='Kochi', destination='Chennai', service_type='express')
        self.as_user(self.c2)
        bid = self.client.post('/api/bookings/', dict(
            cargo_category=c.pk, cargo_description='Rice', quantity=1, total_weight_kg='1000', route=r.pk,
            preferred_dispatch_date=(timezone.localdate() + timedelta(days=3)).isoformat()), format='json').json()['id']
        self.assertEqual(self.start(self.c1, booking=bid).status_code, 400)
        mine = self.start(self.c2, booking=bid)
        self.assertEqual(mine.status_code, 201)
        self.assertTrue(mine.json()['booking_reference'].startswith('BKG-'))

    # ---- access control
    def test_customers_only_see_their_own_conversations(self):
        cid = self.start(self.c1).json()['id']
        self.as_user(self.c2)
        self.assertEqual(self.client.get('/api/conversations/').json(), [])
        self.assertEqual(self.client.get(f'/api/conversations/{cid}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/conversations/{cid}/messages/').status_code, 404)
        self.assertEqual(self.send(cid, 'let me in', self.c2).status_code, 404)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/read/').status_code, 404)

    def test_admins_see_every_conversation(self):
        self.start(self.c1)
        self.start(self.c2)
        self.as_user(self.admin)
        self.assertEqual(len(self.client.get('/api/conversations/').json()), 2)
        self.assertEqual(len(self.client.get('/api/conversations/?q=c2').json()), 1)

    def test_conversations_cannot_be_edited_or_deleted(self):
        cid = self.start().json()['id']
        for m in ('patch', 'put', 'delete'):
            self.assertEqual(getattr(self.client, m)(f'/api/conversations/{cid}/', {}, format='json').status_code, 405)

    def test_only_admins_resolve_and_reopen(self):
        cid = self.start().json()['id']
        self.as_user(self.c1)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/resolve/').status_code, 403)
        self.as_user(self.admin)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/resolve/').json()['status'], 'resolved')
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/resolve/').status_code, 400)
        self.as_user(self.c1)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/reopen/').status_code, 403)
        self.as_user(self.admin)
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/reopen/').json()['status'], 'open')
        self.assertEqual(self.client.post(f'/api/conversations/{cid}/reopen/').status_code, 400)

    def test_anonymous_blocked(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get('/api/conversations/').status_code, (401, 403))

    # ---- messages, sender identity and unread tracking
    def test_reply_and_sender_names(self):
        cid = self.start().json()['id']
        r = self.send(cid, 'It left the terminal this morning.', self.admin)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['sender_role'], r.json()['sender_name']), ('admin', 'boss (support)'))
        self.as_user(self.c1)
        msgs = self.client.get(f'/api/conversations/{cid}/').json()['messages']
        self.assertEqual([m['sender_name'] for m in msgs], ['c1', 'Support team'])      # the customer does not see admin usernames
        self.assertEqual([m['is_mine'] for m in msgs], [True, False])

    def test_unread_counts_on_both_sides_and_marking_read(self):
        cid = self.start().json()['id']
        self.send(cid, 'Checking now.', self.admin)
        self.send(cid, 'It is at Salem.', self.admin2)
        self.as_user(self.c1)
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 2)
        self.assertEqual(self.client.get('/api/conversations/').json()[0]['unread_count'], 2)
        self.as_user(self.admin)
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 1)   # the customer's first message
        self.assertEqual(self.client.get('/api/conversations/?unread=1').json()[0]['id'], cid)
        self.assertEqual(self.client.get('/api/conversations/summary/').json()['unread'], 1)
        self.client.post(f'/api/conversations/{cid}/read/')
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 0)
        self.assertEqual(self.client.get('/api/conversations/?unread=1').json(), [])
        self.as_user(self.c1)                                       # reading by one side does not clear the other's
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 2)
        self.client.post(f'/api/conversations/{cid}/read/')
        self.assertEqual(self.client.get('/api/conversations/unread-count/').json()['count'], 0)

    def test_last_message_preview_and_ordering(self):
        a = self.start(subject='first').json()['id']
        b = self.start(subject='second').json()['id']
        self.send(a, 'newest message here', self.c1)
        self.as_user(self.c1)
        rows = self.client.get('/api/conversations/').json()
        self.assertEqual([r['id'] for r in rows], [a, b])                       # most recent activity first
        self.assertEqual((rows[0]['last_body'], rows[0]['last_sender_role']), ('newest message here', 'customer'))

    def test_polling_returns_only_new_messages(self):
        cid = self.start().json()['id']
        first = self.client.get(f'/api/conversations/{cid}/messages/').json()
        self.send(cid, 'one', self.admin)
        self.send(cid, 'two', self.admin)
        self.as_user(self.c1)
        new = self.client.get(f'/api/conversations/{cid}/messages/?after={first[-1]["id"]}').json()
        self.assertEqual([m['body'] for m in new], ['one', 'two'])
        self.assertEqual(self.client.get(f'/api/conversations/{cid}/messages/?after={new[-1]["id"]}').json(), [])

    def test_message_validation(self):
        cid = self.start().json()['id']
        for text in ('', '   ', 'x' * 2001):
            self.assertEqual(self.send(cid, text, self.c1).status_code, 400)
        self.assertEqual(Message.objects.filter(conversation_id=cid).count(), 1)

    # ---- status
    def test_customer_reply_reopens_a_resolved_conversation(self):
        cid = self.start().json()['id']
        self.as_user(self.admin)
        self.client.post(f'/api/conversations/{cid}/resolve/')
        self.send(cid, 'One more thing.', self.c1)
        self.as_user(self.admin)
        d = self.client.get(f'/api/conversations/{cid}/').json()
        self.assertEqual((d['status'], d['resolved_at']), ('open', None))

    def test_admin_reply_does_not_change_status(self):
        cid = self.start().json()['id']
        self.as_user(self.admin)
        self.client.post(f'/api/conversations/{cid}/resolve/')
        self.send(cid, 'Closing note.', self.admin)
        self.assertEqual(Conversation.objects.get(pk=cid).status, 'resolved')
        self.as_user(self.admin)
        self.assertEqual(len(self.client.get('/api/conversations/?status=resolved').json()), 1)
        self.assertEqual(self.client.get('/api/conversations/?status=open').json(), [])
        s = self.client.get('/api/conversations/summary/').json()
        self.assertEqual((s['open'], s['resolved']), (0, 1))

    # ---- notifications
    def test_notifications_one_per_unread_burst_and_cleared_on_open(self):
        cid = self.start().json()['id']
        self.assertEqual(Notification.objects.filter(kind='new_message').count(), 2)          # both admins, once each
        self.send(cid, 'second', self.c1)
        self.send(cid, 'third', self.c1)
        self.assertEqual(Notification.objects.filter(kind='new_message').count(), 2)          # no pile-up
        self.send(cid, 'Replying.', self.admin)
        self.send(cid, 'And again.', self.admin)
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='admin_reply').count(), 1)
        n = Notification.objects.get(user=self.c1, kind='admin_reply')
        self.assertEqual(n.conversation_id, cid)
        self.as_user(self.c1)
        self.assertEqual(self.client.get('/api/notifications/').json()[0]['conversation'], cid)       # the link the bell follows
        self.client.post(f'/api/conversations/{cid}/read/')
        self.assertFalse(Notification.objects.filter(user=self.c1, kind='admin_reply', is_read=False).exists())
        self.send(cid, 'A later reply.', self.admin)                                          # a fresh burst notifies again
        self.assertEqual(Notification.objects.filter(user=self.c1, kind='admin_reply').count(), 2)

    def test_notifications_are_private(self):
        self.start(self.c1)
        self.as_user(self.c2)
        self.assertEqual(self.client.get('/api/notifications/').json(), [])

    # ---- announcements
    def test_only_admins_send_announcements_to_customers_only(self):
        body = {'title': 'Terminal closed Sunday', 'body': 'Kochi terminal is closed this Sunday for maintenance.'}
        self.as_user(self.c1)
        self.assertEqual(self.client.post('/api/announcements/', body, format='json').status_code, 403)
        self.as_user(self.admin)
        r = self.client.post('/api/announcements/', body, format='json')
        self.assertEqual((r.status_code, r.json()['sent_to']), (201, 2))
        self.assertEqual(Notification.objects.filter(kind='announcement').count(), 2)
        self.assertFalse(Notification.objects.filter(kind='announcement', user__role='admin').exists())
        self.assertEqual(Announcement.objects.count(), 1)
        self.as_user(self.c2)
        self.assertIn('Terminal closed Sunday', self.client.get('/api/notifications/').json()[0]['message'])

    def test_announcement_validation(self):
        self.as_user(self.admin)
        for body in ({'title': '', 'body': 'x' * 20}, {'title': 'Hi there', 'body': 'short'}):
            self.assertEqual(self.client.post('/api/announcements/', body, format='json').status_code, 400)
        self.assertEqual(Announcement.objects.count(), 0)
