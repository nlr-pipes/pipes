from django.test import TestCase

from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import (
    status_visible_items, user_can_see_master, visible_masters,
)
from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


class EntityGroupBindingTest(TestCase):
    """A GroupResourceBinding on the underlying Entity reaches the master (ADR 0029 §8)."""

    def setUp(self):
        make_roles()
        self.user = make_user('u1')
        self.entity = make_master('m1')

    def test_group_binding_on_entity_grants_master_visibility(self):
        bind(self.user, self.entity, 'Admin')
        self.assertTrue(user_can_see_master(self.user, self.entity))
        self.assertIn(self.entity, visible_masters(self.user, 'catalog_model'))

    def test_without_binding_master_not_visible(self):
        self.assertFalse(user_can_see_master(self.user, self.entity))
        self.assertNotIn(self.entity, visible_masters(self.user, 'catalog_model'))


class GetVisibleCatalogsGroupScopedBindingTest(TestCase):
    """A GroupResourceBinding on a CatalogGroup or CatalogUngroupedScope grants no
    Catalog-level binding of its own, but the user must still be able to see the
    parent Catalog — otherwise a group-scoped curator can reach /catalogs/<pk>/
    (the Manage page) directly (user_can_curate_any_scope already accounts for
    this) but has no way to discover the catalog via /catalogs/, /catalogs/<pk>/,
    or /catalogs/<pk>/browse/."""

    def setUp(self):
        make_roles()
        self.user = make_user('scoped_curator')
        self.catalog = make_catalog('Cat')

    def test_catalog_group_binding_grants_catalog_visibility(self):
        bind(self.user, make_group(self.catalog, 'Section A'), 'Curator')
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertIn(self.catalog.pk, visible_ids)

    def test_ungrouped_scope_binding_grants_catalog_visibility(self):
        bind(self.user, CatalogUngroupedScope.objects.create(catalog=self.catalog), 'Curator')
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertIn(self.catalog.pk, visible_ids)

    def test_no_binding_at_all_catalog_not_visible(self):
        make_group(self.catalog, 'Section A')
        visible_ids = set(get_visible_catalogs(self.user).values_list('pk', flat=True))
        self.assertNotIn(self.catalog.pk, visible_ids)


class GroupScopedItemVisibilityTest(TestCase):
    """Mirrors GetVisibleCatalogsGroupScopedBindingTest at the item level: a curator
    whose only grant is on a CatalogGroup/CatalogUngroupedScope sees that catalog's
    in-progress rows, so the item they curate is reachable from its own page."""

    def setUp(self):
        make_roles()
        self.user = make_user('scoped_curator2')
        self.catalog = make_catalog('Cat2')
        self.section = make_group(self.catalog, 'Section A')
        self.item = make_catalog_item(self.catalog, make_master('m2'), group=self.section)

    def test_catalog_group_binding_makes_item_visible(self):
        bind(self.user, self.section, 'Curator')
        self.assertIn(self.item, status_visible_items(self.user, 'catalog_model'))

    def test_ungrouped_scope_binding_makes_item_visible(self):
        bind(self.user, CatalogUngroupedScope.objects.create(catalog=self.catalog), 'Curator')
        self.assertIn(self.item, status_visible_items(self.user, 'catalog_model'))

    def test_no_binding_item_not_visible(self):
        self.assertNotIn(self.item, status_visible_items(self.user, 'catalog_model'))
