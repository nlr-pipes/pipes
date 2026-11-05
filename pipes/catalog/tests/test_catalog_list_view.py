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


def make_catalog_item(catalog, user=None, name=None):
    name = name or f'e-{catalog.name}-{CatalogItem.objects.count()}'
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': e.name})
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    catalog.items.add(item)
    return item


def set_curation(catalog, item, status='curated', approved_public=False):
    from pipes.catalog.models import CatalogCurationItem
    CatalogCurationItem.objects.update_or_create(
        catalog=catalog, item=item, defaults={'status': status},
    )
    CatalogItem.objects.filter(pk=item.pk).update(approved_public=approved_public)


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

    def test_anonymous_total_items_counts_only_approved_public(self):
        """Regression: the public /catalogs/ listing's item/group counts must
        reflect what an anonymous visitor can actually see (curated AND
        approved_public, ADR 0023/0025) — not every item ever added to the
        catalog, which includes drafts, uncurated items, and curated-but-not-
        yet-approved items no anonymous visitor will ever be shown."""
        cat = make_catalog('Test Catalog', is_public=True)
        approved_1 = make_catalog_item(cat, name='approved-1')
        approved_2 = make_catalog_item(cat, name='approved-2')
        curated_not_approved = make_catalog_item(cat, name='curated-not-approved')
        uncurated = make_catalog_item(cat, name='uncurated')
        set_curation(cat, approved_1, status='curated', approved_public=True)
        set_curation(cat, approved_2, status='curated', approved_public=True)
        set_curation(cat, curated_not_approved, status='curated', approved_public=False)
        # uncurated gets no explicit set_curation call — stays at the default
        # 'uncurated' status, approved_public=False.

        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'Test Catalog')
        self.assertEqual(cat_ctx.total_items, 2)

    def test_anonymous_total_groups_counts_only_groups_with_approved_public_items(self):
        """A group whose only items are not approved_public must not count
        toward the public total_groups — same reasoning as total_items."""
        cat = make_catalog('Test Catalog', is_public=True)
        group_with_public_item = CatalogGroup.objects.create(catalog=cat, name='G1', order=1)
        group_without_public_item = CatalogGroup.objects.create(catalog=cat, name='G2', order=2)
        approved = make_catalog_item(cat, name='approved')
        not_approved = make_catalog_item(cat, name='not-approved')
        group_with_public_item.items.add(approved)
        group_without_public_item.items.add(not_approved)
        set_curation(cat, approved, status='curated', approved_public=True)
        set_curation(cat, not_approved, status='curated', approved_public=False)

        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'Test Catalog')
        self.assertEqual(cat_ctx.total_groups, 1)

    def test_authenticated_total_items_counts_all_items_regardless_of_approval(self):
        """An authenticated (non-public) viewer still sees the raw total —
        this view is for catalog management, where an admin needs to see
        every item, not just the publicly-approved subset."""
        cat = make_catalog('WithMixedItems', is_public=True)
        approved = make_catalog_item(cat, name='approved')
        not_approved = make_catalog_item(cat, name='not-approved')
        set_curation(cat, approved, status='curated', approved_public=True)
        set_curation(cat, not_approved, status='uncurated', approved_public=False)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'WithMixedItems')
        self.assertEqual(cat_ctx.total_items, 2)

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
