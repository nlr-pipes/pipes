from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def make_catalog_item(catalog, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=f'e-{catalog.name}', created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': e.name})
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    catalog.items.add(item)
    return item


class CatalogListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.url = reverse('catalog_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_can_access_public_view(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_public_view'])

    def test_anonymous_sees_only_public_catalogs(self):
        public_cat = make_catalog('Public', is_public=True)
        make_catalog('Private', is_public=False)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['catalogs']), [public_cat])

    def test_authenticated_user_can_access(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_sees_public_catalog(self):
        cat = make_catalog('Public', is_public=True)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('Public', names)

    def test_does_not_see_private_catalog_without_binding(self):
        make_catalog('Private', is_public=False)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertNotIn('Private', names)

    def test_sees_private_catalog_via_user_binding(self):
        cat = make_catalog('PrivateUser', is_public=False)
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=cat.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('PrivateUser', names)

    def test_sees_private_catalog_via_group_binding(self):
        cat = make_catalog('PrivateGroup', is_public=False)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=cat.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('PrivateGroup', names)

    def test_total_items_annotated(self):
        cat = make_catalog('WithItems', is_public=True)
        make_catalog_item(cat)
        make_catalog_item(cat)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'WithItems')
        self.assertEqual(cat_ctx.total_items, 2)

    def test_total_groups_annotated(self):
        cat = make_catalog('WithGroups', is_public=True)
        CatalogGroup.objects.create(catalog=cat, name='G1', order=1)
        CatalogGroup.objects.create(catalog=cat, name='G2', order=2)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'WithGroups')
        self.assertEqual(cat_ctx.total_groups, 2)

    def test_default_view_mode_is_list(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['view_mode'], 'list')

    def test_grid_view_mode_from_query_param(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url + '?view=grid')
        self.assertEqual(response.context['view_mode'], 'grid')

    def test_total_count_in_context(self):
        make_catalog('C1', is_public=True)
        make_catalog('C2', is_public=True)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['total_count'], 2)
