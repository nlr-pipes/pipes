from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


class CatalogCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_access_group_create', args=[self.catalog.pk])

    def test_requires_login(self):
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_and_attach_new_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'NLR Team', 'description': 'desc'})
        group = AccessGroup.objects.get(name='NLR Team')
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=group, user=self.user, role=self.admin_role
            ).exists()
        )

    def test_missing_name_returns_error(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'description': 'desc'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AccessGroup.objects.filter(description='desc').exists())


class CatalogCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_admin = User.objects.create_user(username='catadmin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.member_user = User.objects.create_user(username='member', password='pass')
        self.catalog = make_catalog('Cat', user=self.catalog_admin)
        bind_user_as_admin(self.catalog_admin, self.catalog)

        self.group = AccessGroup.objects.create(name='TeamA')
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )

        self.add_url = reverse(
            'catalog_access_group_member_add', args=[self.catalog.pk, self.group.pk]
        )

    def _remove_url(self, uid):
        return reverse(
            'catalog_access_group_member_remove', args=[self.catalog.pk, self.group.pk, uid]
        )

    def _role_url(self, uid):
        return reverse(
            'catalog_access_group_member_role_update', args=[self.catalog.pk, self.group.pk, uid]
        )

    def test_add_member_requires_catalog_admin_not_group_admin(self):
        # catalog_admin is Catalog Admin but NOT a member of self.group at all —
        # the add must still succeed, proving the gate is resource-admin, not
        # group-internal-admin.
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.catalog_admin).exists()
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_add_member_success(self):
        self.client.force_login(self.catalog_admin)
        self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.viewer_role
            ).exists()
        )

    def test_remove_member_success(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_remove_member_blocked_when_it_would_leave_catalog_without_admin(self):
        # Make self.group the catalog's ONLY Admin coverage by giving member_user
        # the Admin role in it and removing the catalog_admin's own UserResourceBinding
        # admin coverage. The acting user is a superuser (bypasses the resource-admin
        # gate) so the test isolates the "last admin" guard rather than the 403 gate.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        superuser = User.objects.create_superuser(username='root', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_update_role_success(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_update_role_blocked_same_as_remove(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        superuser = User.objects.create_superuser(username='root2', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.viewer_role.pk}
        )
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.admin_role
            ).exists()
        )

    def test_non_catalog_admin_gets_403_for_all_three_actions(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.other)

        response = self.client.post(
            self.add_url, {'user_id': self.other.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 403)
