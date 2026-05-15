from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding
from pipes.configloader.models import ConfigRecord


class AccessGroupListViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')

    def test_unauthenticated_redirects(self):
        response = self.client.get(reverse('access_group_list'))
        self.assertEqual(response.status_code, 302)

    def test_only_shows_groups_created_by_user(self):
        my_group = AccessGroup.objects.create(name='Mine', created_by=self.user)
        AccessGroup.objects.create(name='Theirs', created_by=self.other)
        self.client.force_login(self.user)
        response = self.client.get(reverse('access_group_list'))
        self.assertEqual(response.status_code, 200)
        groups = list(response.context['access_groups'])
        self.assertIn(my_group, groups)
        self.assertNotIn(AccessGroup.objects.get(name='Theirs'), groups)


class AccessGroupCreateViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass')

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('access_group_create'))
        self.assertEqual(response.status_code, 200)

    def test_post_creates_group_and_redirects(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('access_group_create'),
            {'name': 'New Group', 'description': 'Desc'},
        )
        self.assertEqual(response.status_code, 302)
        group = AccessGroup.objects.get(name='New Group')
        self.assertEqual(group.created_by, self.user)

    def test_post_missing_name_rerenders_form(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('access_group_create'), {'name': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'required')


class AccessGroupDetailViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.member = User.objects.create_user(username='member', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.owner)

    def test_owner_can_view(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('access_group_detail', args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)

    def test_outsider_gets_403(self):
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('access_group_detail', args=[self.group.pk]))
        self.assertEqual(response.status_code, 403)

    def test_add_member(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.member, self.group.users.all())

    def test_add_member_already_in_group_returns_200(self):
        self.group.users.add(self.member)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)

    def test_remove_member(self):
        self.group.users.add(self.member)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.member, self.group.users.all())

    def test_non_owner_cannot_add_member(self):
        self.client.force_login(self.outsider)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_cannot_add_member(self):
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])

    def test_unauthenticated_cannot_remove_member(self):
        self.group.users.add(self.member)
        response = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])


class AccessGroupDeleteViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.owner)

    def test_owner_can_delete_unbound_group(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_delete_blocked_when_group_has_bindings(self):
        record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.owner)
        role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=record.pk, role=role
        )
        self.client.force_login(self.owner)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'bound to')
        self.assertTrue(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_non_owner_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_redirects(self):
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 302)
