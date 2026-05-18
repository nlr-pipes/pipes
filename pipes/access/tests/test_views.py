# pipes/access/tests/test_views.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.configloader.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_group(name, owner, role):
    group = AccessGroup.objects.create(name=name)
    GroupMembership.objects.create(user=owner, group=group, role=role)
    return group


class AccessGroupListViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')

    def test_unauthenticated_redirects(self):
        self.assertEqual(self.client.get(reverse('access_group_list')).status_code, 302)

    def test_only_shows_groups_user_is_member_of(self):
        my_group = make_group('Mine', self.user, self.admin_role)
        make_group('Theirs', self.other, self.admin_role)
        self.client.force_login(self.user)
        groups = list(self.client.get(reverse('access_group_list')).context['access_groups'])
        self.assertIn(my_group, groups)
        self.assertNotIn(AccessGroup.objects.get(name='Theirs'), groups)


class AccessGroupCreateViewTest(TestCase):
    def setUp(self):
        make_role('Admin', 4)
        self.user = User.objects.create_user(username='owner', password='pass')

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('access_group_create')).status_code, 200)

    def test_post_creates_group_and_adds_creator_as_admin(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': 'New Group', 'description': 'Desc'})
        self.assertEqual(resp.status_code, 302)
        group = AccessGroup.objects.get(name='New Group')
        self.assertTrue(
            GroupMembership.objects.filter(user=self.user, group=group, role__name='Admin').exists()
        )

    def test_post_missing_name_rerenders_form(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'required')


class AccessGroupDetailViewTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.editor_role = make_role('Editor', 3)
        self.admin_role = make_role('Admin', 4)
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.member = User.objects.create_user(username='member', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')
        self.group = make_group('GRP', self.owner, self.admin_role)

    def test_owner_can_view(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 200)

    def test_outsider_gets_403(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 403)

    def test_add_member_creates_group_membership_with_role(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(GroupMembership.objects.filter(
            user=self.member, group=self.group, role=self.viewer_role
        ).exists())

    def test_add_member_without_role_id_returns_error(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_remove_member_deletes_group_membership(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_update_member_role(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_role_update', args=[self.group.pk, self.member.pk]),
            {'role_id': self.editor_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            GroupMembership.objects.get(user=self.member, group=self.group).role,
            self.editor_role,
        )

    def test_non_owner_cannot_add_member(self):
        self.client.force_login(self.outsider)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_unauthenticated_cannot_add_member(self):
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])


class AccessGroupDeleteViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.owner = User.objects.create_user(username='owner2', password='pass')
        self.other = User.objects.create_user(username='other2', password='pass')
        self.group = make_group('GRP2', self.owner, self.admin_role)

    def test_owner_can_delete_unbound_group(self):
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_delete_blocked_when_group_has_bindings(self):
        record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.owner)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=record.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'bound to')
        self.assertTrue(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_non_owner_gets_403(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('access_group_delete', args=[self.group.pk])).status_code, 403)
