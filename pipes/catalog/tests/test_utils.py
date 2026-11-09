from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.helpers.utils import (
    get_user_role_on_catalog_item, get_visible_catalog_items, get_visible_catalogs,
)
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_model_entry(name, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


class GetUserRoleOnCatalogItemEntityGroupBindingTest(TestCase):
    """GroupResourceBinding on the underlying Entity must grant a role on the CatalogItem."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity, _, self.item = make_catalog_model_entry('m1')
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)

    def test_group_binding_on_entity_grants_role(self):
        ct_entity = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk,
        )
        role = get_user_role_on_catalog_item(self.user, self.item)
        self.assertIsNotNone(role)
        self.assertEqual(role.level, 5)

    def test_no_binding_returns_none(self):
        role = get_user_role_on_catalog_item(self.user, self.item)
        self.assertIsNone(role)


class GetVisibleCatalogItemsEntityGroupBindingTest(TestCase):
    """GroupResourceBinding on the underlying Entity must make the item visible."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity, _, self.item = make_catalog_model_entry('m1')
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)

    def test_group_binding_on_entity_makes_item_visible(self):
        ct_entity = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk,
        )
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertIn(self.item, visible)

    def test_without_binding_item_not_visible(self):
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertNotIn(self.item, visible)


class GetVisibleCatalogsGroupScopedBindingTest(TestCase):
    """A GroupResourceBinding on a CatalogGroup or CatalogUngroupedScope grants no
    Catalog-level binding of its own, but the user must still be able to see the
    parent Catalog — otherwise a group-scoped curator can reach /catalogs/<pk>/
    (the Manage page) directly (user_can_curate_any_scope already accounts for
    this) but has no way to discover the catalog via /catalogs/, /catalogs/<pk>/,
    or /catalogs/<pk>/browse/."""

    def setUp(self):
        make_role('Curator', 4)
        self.user = User.objects.create_user(username='scoped_curator', password='pass')
        self.catalog = Catalog.objects.create(name='Cat', is_public=False)
        self.group = AccessGroup.objects.create(name='Section Team')

    def _bind(self, content_object, role_name='Curator'):
        role = make_role(role_name, {'Curator': 4, 'Admin': 5}[role_name])
        ct = ContentType.objects.get_for_model(type(content_object))
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=content_object.pk,
        )
        GroupMembership.objects.create(user=self.user, group=self.group, role=role)

    def test_catalog_group_binding_grants_catalog_visibility(self):
        catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Section A')
        self._bind(catalog_group)
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertIn(self.catalog.pk, visible_ids)

    def test_ungrouped_scope_binding_grants_catalog_visibility(self):
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self._bind(scope)
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertIn(self.catalog.pk, visible_ids)

    def test_no_binding_at_all_catalog_not_visible(self):
        CatalogGroup.objects.create(catalog=self.catalog, name='Section A')
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertNotIn(self.catalog.pk, visible_ids)


class GetVisibleCatalogItemsGroupScopedBindingTest(TestCase):
    """Mirrors GetVisibleCatalogsGroupScopedBindingTest at the item level: a curator
    whose only grant is a GroupResourceBinding on a CatalogGroup/CatalogUngroupedScope
    must still be able to see (and therefore open the detail page for) items placed in
    that group — otherwise the catalog/browse pages list the item but its own detail
    page 404s for the very user who is supposed to curate it."""

    def setUp(self):
        make_role('Curator', 4)
        self.user = User.objects.create_user(username='scoped_curator2', password='pass')
        self.catalog = Catalog.objects.create(name='Cat2', is_public=False)
        self.group = AccessGroup.objects.create(name='Section Team 2')
        self.entity, _, self.item = make_catalog_model_entry('m2')
        self.catalog.items.add(self.item)

    def _bind(self, content_object):
        role = make_role('Curator', 4)
        ct = ContentType.objects.get_for_model(type(content_object))
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=content_object.pk,
        )
        GroupMembership.objects.create(user=self.user, group=self.group, role=role)

    def test_catalog_group_binding_makes_item_visible(self):
        catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Section A')
        catalog_group.items.add(self.item)
        self._bind(catalog_group)
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertIn(self.item, visible)

    def test_ungrouped_scope_binding_makes_item_visible(self):
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self._bind(scope)
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertIn(self.item, visible)
