from django.test import TestCase
from django.urls import reverse

from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


def live_meta(name):
    return {'name': name, 'description': 'd'}


class CatalogListViewTest(TestCase):

    def setUp(self):
        make_roles()
        self.url = reverse('catalog_list')
        self.user = make_user('u1')

    def ctx(self, response, name):
        return next(c for c in response.context['catalogs'] if c.name == name)

    def item(self, catalog, name, status='version_curated', **kw):
        return make_catalog_item(catalog, make_master(name), status, **kw)

    def test_anonymous_can_access_public_view(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_public_view'])

    def test_anonymous_sees_only_public_catalogs(self):
        public_cat = make_catalog('Public', is_public=True)
        make_catalog('Private', is_public=False)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['catalogs']), [public_cat])

    def test_private_catalog_visible_only_with_binding(self):
        cat = make_catalog('Private', is_public=False)
        self.client.force_login(self.user)
        names = [c.name for c in self.client.get(self.url).context['catalogs']]
        self.assertNotIn('Private', names)
        bind(self.user, cat, 'Viewer')
        names = [c.name for c in self.client.get(self.url).context['catalogs']]
        self.assertIn('Private', names)

    def test_catalog_list_counts_live_items(self):
        cat = make_catalog('Counted', is_public=True)
        self.item(cat, 'live1', live=live_meta('live1'))
        self.item(cat, 'live2', live=live_meta('live2'))
        self.item(cat, 'pending-only', status='curation_required', pending=live_meta('p'))
        self.item(cat, 'archived', live=live_meta('a'), archived=True)
        self.client.force_login(self.user)
        self.assertEqual(self.ctx(self.client.get(self.url), 'Counted').total_items, 2)

    def test_status_only_rows_counted_for_bound_viewer_matching_browse(self):
        cat = make_catalog('Bound', is_public=False)
        bind(self.user, cat, 'Viewer')
        self.item(cat, 'live', live=live_meta('live'))
        self.item(cat, 'pending-only', status='curation_required', pending=live_meta('p'))
        self.client.force_login(self.user)
        self.assertEqual(self.ctx(self.client.get(self.url), 'Bound').total_items, 2)
        browse = self.client.get(reverse('catalog_browse', args=[cat.pk]))
        self.assertEqual(browse.context['total_items'], 2)

    def test_status_only_rows_not_counted_for_unbound_viewer(self):
        cat = make_catalog('Open', is_public=True)
        self.item(cat, 'live', live=live_meta('live'))
        self.item(cat, 'pending-only', status='curation_required', pending=live_meta('p'))
        self.client.force_login(self.user)
        self.assertEqual(self.ctx(self.client.get(self.url), 'Open').total_items, 1)

    def test_counts_are_per_catalog(self):
        a = make_catalog('A', is_public=True)
        b = make_catalog('B', is_public=True)
        self.item(a, 'a1', live=live_meta('a1'))
        self.item(b, 'b1', live=live_meta('b1'))
        self.item(b, 'b2', live=live_meta('b2'))
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(self.ctx(response, 'A').total_items, 1)
        self.assertEqual(self.ctx(response, 'B').total_items, 2)

    def test_total_groups_annotated(self):
        cat = make_catalog('WithGroups', is_public=True)
        make_group(cat, 'G1')
        make_group(cat, 'G2', order=1)
        self.client.force_login(self.user)
        self.assertEqual(self.ctx(self.client.get(self.url), 'WithGroups').total_groups, 2)

    def test_anonymous_total_items_counts_only_approved_public_live(self):
        cat = make_catalog('Test Catalog', is_public=True)
        self.item(cat, 'a1', live=live_meta('a1'), approved_public=True)
        self.item(cat, 'a2', live=live_meta('a2'), approved_public=True)
        self.item(cat, 'curated-not-approved', live=live_meta('c'))
        self.item(cat, 'uncurated', status='curation_required', pending=live_meta('u'))
        response = self.client.get(self.url)
        self.assertEqual(self.ctx(response, 'Test Catalog').total_items, 2)

    def test_anonymous_total_groups_counts_only_groups_with_visible_items(self):
        cat = make_catalog('Test Catalog', is_public=True)
        g1 = make_group(cat, 'G1')
        g2 = make_group(cat, 'G2', order=1)
        self.item(cat, 'approved', live=live_meta('a'), approved_public=True, group=g1)
        self.item(cat, 'not-approved', live=live_meta('n'), group=g2)
        response = self.client.get(self.url)
        self.assertEqual(self.ctx(response, 'Test Catalog').total_groups, 1)

    def test_authenticated_total_items_counts_live_regardless_of_approval(self):
        cat = make_catalog('Mixed', is_public=True)
        self.item(cat, 'approved', live=live_meta('a'), approved_public=True)
        self.item(cat, 'not-approved', live=live_meta('n'))
        self.client.force_login(self.user)
        self.assertEqual(self.ctx(self.client.get(self.url), 'Mixed').total_items, 2)

    def test_search_and_total_count(self):
        make_catalog('C1', is_public=True)
        make_catalog('C2', is_public=True)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).context['total_count'], 2)
        response = self.client.get(self.url + '?q=c2')
        self.assertEqual([c.name for c in response.context['catalogs']], ['C2'])
