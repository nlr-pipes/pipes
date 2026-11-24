from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth.models import User
from django.core import mail
from django.test import RequestFactory, TestCase
from django.utils import timezone
from pipes.access.helpers.invitations import (
    create_or_update_invitation, effective_status, send_invitation,
    revoke_invitation, update_invitation, apply_invitations_for_user,
)
from pipes.access.helpers.notify import send_invitation_email
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership, InvitationStatus


class CreateOrUpdateInvitationTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group = AccessGroup.objects.create(name='G')
        self.admin = User.objects.create_user(username='a', email='a@x.com', password='p')

    def test_creates_new_pending_invitation_lowercased(self):
        inv, err = create_or_update_invitation('Foo@X.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertEqual(inv.email, 'foo@x.com')
        self.assertEqual(inv.status, InvitationStatus.PENDING)

    def test_rejects_active_user_email(self):
        User.objects.create_user(username='b', email='b@x.com', password='p', is_active=True)
        inv, err = create_or_update_invitation('B@X.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(inv)
        self.assertIn('already', err)

    def test_allows_inactive_user_email(self):
        User.objects.create_user(username='c', email='c@x.com', password='p', is_active=False)
        inv, err = create_or_update_invitation('c@x.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertIsNotNone(inv)

    def test_rejects_group_without_role(self):
        inv, err = create_or_update_invitation('e@x.com', group=self.group, role=None, invited_by=self.admin)
        self.assertIsNone(inv)
        self.assertIsNotNone(err)
        self.assertFalse(AccessInvitation.objects.filter(email__iexact='e@x.com').exists())

    def test_second_invite_same_email_group_updates_in_place(self):
        role2 = AccessRole.objects.create(name='Editor', level=3)
        first, _ = create_or_update_invitation('d@x.com', group=self.group, role=self.role, invited_by=self.admin)
        send_invitation(first)
        second, err = create_or_update_invitation('d@x.com', group=self.group, role=role2, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertEqual(second.pk, first.pk)
        second.refresh_from_db()
        self.assertEqual(second.role, role2)
        self.assertEqual(second.status, InvitationStatus.SENT)  # untouched by role edit


class SendResendRevokeTest(TestCase):
    def setUp(self):
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='t0')

    def test_send_sets_sent_status_and_expiry(self):
        send_invitation(self.inv)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, InvitationStatus.SENT)
        self.assertIsNotNone(self.inv.sent_at)
        self.assertAlmostEqual(
            (self.inv.expires_at - self.inv.sent_at).total_seconds(), timedelta(days=14).total_seconds(), delta=5,
        )

    def test_effective_status_expired_when_past_expiry(self):
        send_invitation(self.inv)
        AccessInvitation.objects.filter(pk=self.inv.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.inv.refresh_from_db()
        self.assertEqual(effective_status(self.inv), InvitationStatus.EXPIRED)

    def test_resend_resets_clock_from_expired(self):
        send_invitation(self.inv)
        AccessInvitation.objects.filter(pk=self.inv.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.inv.refresh_from_db()
        old_token = self.inv.token
        send_invitation(self.inv)
        self.inv.refresh_from_db()
        self.assertEqual(effective_status(self.inv), InvitationStatus.SENT)
        self.assertNotEqual(self.inv.token, old_token)

    def test_revoke_sets_status(self):
        err = revoke_invitation(self.inv)
        self.assertIsNone(err)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, InvitationStatus.REVOKED)

    def test_send_rejects_revoked_invitation(self):
        self.inv.status = InvitationStatus.REVOKED
        self.inv.save()
        err = send_invitation(self.inv)
        self.assertIsNotNone(err)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, InvitationStatus.REVOKED)

    def test_revoke_rejects_accepted_invitation(self):
        self.inv.status = InvitationStatus.ACCEPTED
        self.inv.accepted_at = timezone.now()
        self.inv.save()
        err = revoke_invitation(self.inv)
        self.assertIsNotNone(err)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, InvitationStatus.ACCEPTED)


class UpdateInvitationTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group = AccessGroup.objects.create(name='G')
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='t1', group=self.group, role=self.role)

    def test_edit_role_while_pending(self):
        role2 = AccessRole.objects.create(name='Editor', level=3)
        err = update_invitation(self.inv, group=self.group, role=role2)
        self.assertIsNone(err)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.role, role2)

    def test_edit_rejected_once_accepted(self):
        self.inv.status = InvitationStatus.ACCEPTED
        self.inv.save()
        err = update_invitation(self.inv, group=self.group, role=self.role)
        self.assertIsNotNone(err)

    def test_update_rejects_group_without_role(self):
        err = update_invitation(self.inv, group=self.group, role=None)
        self.assertIsNotNone(err)
        self.inv.refresh_from_db()
        # Unchanged: still has its original role, not nulled out.
        self.assertEqual(self.inv.role, self.role)
        self.assertEqual(self.inv.group, self.group)


class ApplyInvitationsForUserTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group_a = AccessGroup.objects.create(name='A')
        self.group_b = AccessGroup.objects.create(name='B')

    def test_applies_all_matching_invitations(self):
        AccessInvitation.objects.create(email='a@x.com', token='t1', group=self.group_a, role=self.role, status=InvitationStatus.SENT)
        AccessInvitation.objects.create(email='A@X.com', token='t2', group=self.group_b, role=self.role, status=InvitationStatus.SENT)
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertTrue(GroupMembership.objects.filter(user=user, group=self.group_a).exists())
        self.assertTrue(GroupMembership.objects.filter(user=user, group=self.group_b).exists())
        self.assertEqual(
            AccessInvitation.objects.filter(email__iexact='a@x.com').count(),
            AccessInvitation.objects.filter(email__iexact='a@x.com', status=InvitationStatus.ACCEPTED).count(),
        )

    def test_bare_invitation_accepted_with_no_membership_side_effect(self):
        AccessInvitation.objects.create(email='a@x.com', token='t3', status=InvitationStatus.SENT)
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertEqual(GroupMembership.objects.filter(user=user).count(), 0)

    def test_expired_invitation_left_expired_not_accepted(self):
        inv = AccessInvitation.objects.create(
            email='a@x.com', token='t4', group=self.group_a, role=self.role,
            status=InvitationStatus.SENT, expires_at=timezone.now() - timedelta(days=1),
        )
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertFalse(GroupMembership.objects.filter(user=user, group=self.group_a).exists())
        inv.refresh_from_db()
        self.assertNotEqual(inv.status, InvitationStatus.ACCEPTED)

    def test_existing_membership_not_duplicated(self):
        GroupMembership.objects.create(
            user=User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True),
            group=self.group_a, role=self.role,
        )
        AccessInvitation.objects.create(email='a@x.com', token='t5', group=self.group_a, role=self.role, status=InvitationStatus.SENT)
        user = User.objects.get(email='a@x.com')
        apply_invitations_for_user(user)  # must not raise IntegrityError
        self.assertEqual(GroupMembership.objects.filter(user=user, group=self.group_a).count(), 1)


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

    @patch('pipes.access.helpers.notify.send_mail', side_effect=Exception('boom'))
    def test_returns_false_on_send_failure(self, _mock):
        result = send_invitation_email(self.factory.get('/'), self.inv)
        self.assertFalse(result)
