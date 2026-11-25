from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership, InvitationStatus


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
        self.assertEqual(inv.status, InvitationStatus.SENT)
        self.client.post(reverse('access_group_invite_revoke', args=[self.group.pk, inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, InvitationStatus.REVOKED)

    def test_update_role(self):
        inv = AccessInvitation.objects.create(email='new@x.com', token='tk2', group=self.group, role=self.contrib_role)
        editor_role = make_role('Editor', 3)
        self.client.post(
            reverse('access_group_invite_update', args=[self.group.pk, inv.pk]),
            {'role_id': editor_role.pk},
        )
        inv.refresh_from_db()
        self.assertEqual(inv.role, editor_role)


class GlobalInvitationListViewTest(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(username='su', email='su@x.com', password='p')
        self.plain_admin = User.objects.create_user(username='admin', email='admin@x.com', password='p')
        self.role = make_role('Contributor', 2)
        self.group = AccessGroup.objects.create(name='G')

    def test_non_superuser_forbidden(self):
        self.client.force_login(self.plain_admin)
        self.assertEqual(self.client.get(reverse('access_invitation_list')).status_code, 403)

    def test_superuser_can_create_bare_invitation(self):
        self.client.force_login(self.superuser)
        resp = self.client.post(reverse('access_invitation_create'), {'email': 'bare@x.com'})
        self.assertEqual(resp.status_code, 302)
        inv = AccessInvitation.objects.get(email='bare@x.com')
        self.assertIsNone(inv.group)

    def test_superuser_can_upgrade_bare_to_group_invitation(self):
        inv = AccessInvitation.objects.create(email='bare2@x.com', token='tkb')
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('access_invitation_update', args=[inv.pk]),
            {'group_id': self.group.pk, 'role_id': self.role.pk},
        )
        inv.refresh_from_db()
        self.assertEqual(inv.group, self.group)
        self.assertEqual(inv.role, self.role)

    def test_superuser_can_clear_group_from_invitation(self):
        inv = AccessInvitation.objects.create(
            email='grouped@x.com', token='tkg', group=self.group, role=self.role,
        )
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('access_invitation_update', args=[inv.pk]),
            {'group_id': '', 'role_id': ''},
        )
        inv.refresh_from_db()
        self.assertIsNone(inv.group)
        self.assertIsNone(inv.role)

    def test_update_rejects_group_without_role(self):
        inv = AccessInvitation.objects.create(
            email='grouped2@x.com', token='tkg2', group=self.group, role=self.role,
        )
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('access_invitation_update', args=[inv.pk]),
            {'group_id': self.group.pk, 'role_id': ''},
        )
        inv.refresh_from_db()
        # Unchanged: rejected because group would be set without a role.
        self.assertEqual(inv.group, self.group)
        self.assertEqual(inv.role, self.role)

    def test_non_superuser_cannot_create_invitation(self):
        self.client.force_login(self.plain_admin)
        resp = self.client.post(reverse('access_invitation_create'), {'email': 'nope@x.com'})
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(AccessInvitation.objects.filter(email='nope@x.com').exists())

    def test_send_then_revoke(self):
        inv = AccessInvitation.objects.create(email='global@x.com', token='tkglobal')
        self.client.force_login(self.superuser)
        self.client.post(reverse('access_invitation_send', args=[inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, InvitationStatus.SENT)
        self.client.post(reverse('access_invitation_revoke', args=[inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, InvitationStatus.REVOKED)
