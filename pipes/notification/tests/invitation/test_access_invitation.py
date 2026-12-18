from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.access.models import AccessGroup, AccessInvitation, AccessRole
from pipes.notification.helpers.invitation.access_invitation import send_invitation_email


class SendInvitationEmailTest(TestCase):
    def setUp(self):
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='tok-email')
        self.factory = RequestFactory()

    def test_sends_email_with_link_no_role_mentioned(self):
        request = self.factory.get('/')
        result = send_invitation_email(request, self.inv)
        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('tok-email', mail.outbox[0].body)

    @patch('pipes.notification.helpers.invitation.access_invitation.send_mail', side_effect=Exception('boom'))
    def test_returns_false_on_send_failure(self, _mock):
        result = send_invitation_email(self.factory.get('/'), self.inv)
        self.assertFalse(result)

    def test_body_does_not_mention_role(self):
        role = AccessRole.objects.create(name='Zebra Role', level=2)
        group = AccessGroup.objects.create(name='Herd')
        inv = AccessInvitation.objects.create(
            email='b@x.com', token='tok-role', group=group, role=role)
        self.assertTrue(send_invitation_email(self.factory.get('/'), inv))
        self.assertNotIn('Zebra Role', mail.outbox[0].body)
        self.assertIn('Herd', mail.outbox[0].subject)
