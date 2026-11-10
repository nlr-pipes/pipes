from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class GroupInvitationViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contrib_role = make_role('Contributor', 2)
        self.admin = User.objects.create_user(username='admin', email='admin@x.com', password='p')
        self.group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.admin, group=self.group, role=self.admin_role)
        self.client.force_login(self.admin)

    def test_non_admin_cannot_invite(self):
        viewer = User.objects.create_user(username='v', email='v@x.com', password='p')
        GroupMembership.objects.create(user=viewer, group=self.group, role=make_role('Viewer', 1))
        self.client.force_login(viewer)
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'new@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertEqual(resp.status_code, 403)

    def test_admin_creates_invitation(self):
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'new@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(AccessInvitation.objects.filter(email='new@x.com', group=self.group).exists())

    def test_invite_active_user_email_rejected(self):
        User.objects.create_user(username='x', email='x@x.com', password='p', is_active=True)
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'x@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertContains(resp, 'already', status_code=200)
        self.assertFalse(AccessInvitation.objects.filter(email='x@x.com').exists())

    def test_send_then_revoke(self):
        inv = AccessInvitation.objects.create(email='new@x.com', token='tk', group=self.group, role=self.contrib_role)
        self.client.post(reverse('access_group_invite_send', args=[self.group.pk, inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, AccessInvitation.SENT)
        self.client.post(reverse('access_group_invite_revoke', args=[self.group.pk, inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, AccessInvitation.REVOKED)

    def test_update_role(self):
        inv = AccessInvitation.objects.create(email='new@x.com', token='tk2', group=self.group, role=self.contrib_role)
        editor_role = make_role('Editor', 3)
        self.client.post(
            reverse('access_group_invite_update', args=[self.group.pk, inv.pk]),
            {'role_id': editor_role.pk},
        )
        inv.refresh_from_db()
        self.assertEqual(inv.role, editor_role)
