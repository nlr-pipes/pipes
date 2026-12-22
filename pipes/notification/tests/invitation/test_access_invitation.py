from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.access.models import AccessGroup, AccessInvitation, AccessRole
from pipes.notification.helpers.invitation.access_invitation import build_invitation_plan
from pipes.notification.helpers.plan import safe_build, send_plans


def send_invitation_email(request, invitation):
    """Build and send in false mode (the invitee is emailed); True when a message went out."""
    before = len(mail.outbox)
    plan = safe_build(build_invitation_plan, request, invitation)
    send_plans([plan] if plan else [], set(), None)
    return len(mail.outbox) > before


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

    @patch('pipes.notification.helpers.plan.EmailMessage.send', side_effect=Exception('boom'))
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


class InvitationPlanTest(SendInvitationEmailTest):
    def test_invitee_is_one_ticked_by_default_group_and_nothing_else(self):
        plan = build_invitation_plan(self.factory.get('/'), self.inv)
        self.assertEqual([(g.key, g.addresses, g.default_ticked, g.fixed) for g in plan.to],
                         [('invitee', ['a@x.com'], True, False)])
        self.assertEqual(plan.cc, [])
        self.assertFalse(plan.html)
        self.assertIn('/account/invite/tok-email/', plan.body)

    def test_invite_url_override_is_used_for_the_preview(self):
        plan = build_invitation_plan(self.factory.get('/'), self.inv, invite_url='(link made on send)')
        self.assertIn('(link made on send)', plan.body)
        self.assertNotIn('tok-email', plan.body)
