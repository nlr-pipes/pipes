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


class CatalogAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.group = AccessGroup.objects.create(name='TeamA')
        # Attach is scoped to groups the acting admin belongs to (ADR 0021 §4).
        GroupMembership.objects.create(group=self.group, user=self.user, role=self.viewer_role)
        self.url = reverse('catalog_access_group_add', args=[self.catalog.pk])

    def test_requires_login(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_add_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'group_id': self.group.pk})
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )

    def test_missing_group_id_returns_error(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'select a group')

    def test_duplicate_binding_returns_error(self):
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertContains(response, 'already has access')


class CatalogAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='admin2', password='pass')
        self.catalog = make_catalog('Cat2', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.group = AccessGroup.objects.create(name='TeamB')
        ct = ContentType.objects.get_for_model(Catalog)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )
        self.url = reverse('catalog_access_group_revoke', args=[self.catalog.pk, self.group.pk])

    def test_requires_login(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)

    def test_admin_can_revoke(self):
        self.client.force_login(self.user)
        self.client.post(self.url)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )
