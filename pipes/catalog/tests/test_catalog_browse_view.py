from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


def meta(name, type_val='Capacity Expansion', **extra):
    return {'name': name, 'type': type_val, 'description': 'desc', **extra}


class BrowseBase(TestCase):
    def setUp(self):
        make_roles()
        self.owner = make_user('owner')
        self.other = make_user('other')
        self.catalog = make_catalog('Test Cat', is_public=False, admin=self.owner)
        self.group = make_group(self.catalog, 'Group1', order=1)
        CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.url = reverse('catalog_browse', args=[self.catalog.pk])

    def add(self, name, kind='catalog_model', status='published', group=None,
            catalog=None, **kw):
        entity = make_master(name, kind=kind)
        return make_catalog_item(catalog or self.catalog, entity, status, group=group, **kw)

    def sections(self, response):
        gw = {gd['group'].name: gd['items'] for gd in response.context['groups_with_items']}
        return gw, response.context['ungrouped_items']


class CatalogBrowseViewTests(BrowseBase):
    def setUp(self):
        super().setUp()
        self.item1 = self.add('ModelA', group=self.group, live=meta('ModelA'))
        self.item2 = self.add('DatasetB', kind='catalog_dataset', live={'name': 'DatasetB'})

    def test_anonymous_gets_404_for_private_catalog(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_anonymous_can_browse_public_catalog(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_404_for_non_visible_catalog(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_context_keys_present(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        for key in ('catalog', 'groups_with_items', 'ungrouped_items', 'is_admin', 'view_mode'):
            self.assertIn(key, resp.context)
        self.assertTrue(resp.context['right_sidebar_hidden'])

    def test_header_shows_the_item_total_under_the_catalog_name(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['total_items'], 2)
        self.assertEqual(resp.context['shown_items'], 2)
        html = resp.content.decode()
        self.assertIn('catalog-browse-head-name', html)
        self.assertIn('>\n            2 items\n          <', html)

    def test_header_says_how_many_items_a_search_shows(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url, {'q': 'ModelA'})
        self.assertEqual((resp.context['shown_items'], resp.context['total_items']), (1, 2))
        self.assertIn('1 of 2 items shown', resp.content.decode())

    def test_sections_group_items_by_group_id(self):
        self.client.force_login(self.owner)
        gw, ungrouped = self.sections(self.client.get(self.url))
        self.assertEqual(gw['Group1'], [self.item1])
        self.assertEqual(ungrouped, [self.item2])

    def test_view_mode_default_grid_and_list(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url).context['view_mode'], 'grid')
        resp = self.client.get(self.url + '?view=list')
        self.assertEqual(resp.context['view_mode'], 'list')
        self.assertContains(resp, 'ModelA')

    def test_is_admin_true_for_owner_false_for_viewer(self):
        self.client.force_login(self.owner)
        self.assertTrue(self.client.get(self.url).context['is_admin'])
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['is_admin'])

    def test_archived_items_not_listed(self):
        self.add('Gone', live=meta('Gone'), archived=True)
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertNotContains(resp, 'Gone')


class CatalogBrowseStatusAndSearchTests(BrowseBase):
    def test_list_view_has_status_and_public_columns(self):
        """List view: status and public approval sit in their own columns, after Type and
        before Description, never inside the Name cell."""
        self.add('PublicOne', status='published', live=meta('PublicOne'), approved_public=True)
        bind(self.other, self.catalog, 'Viewer')
        self.client.force_login(self.other)
        html = self.client.get(self.url, {'view': 'list'}).content.decode()
        head = html[html.index('<thead'):html.index('</thead>')]
        cols = [h for h in ('>Name<', '>Kind<', '>Type<', '>Status<', '>Public<', '>Description<')]
        positions = [head.index(c) for c in cols]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('k-status-stack', html)
        row = html[html.index('title="PublicOne"'):]
        name_cell = row[:row.index('</td>')]
        self.assertNotIn('k-status-badge', name_cell)

    def test_browse_status_only_row_has_no_metadata(self):
        secret = meta('PendingOnlyName', description='PENDINGBODYTEXT')
        item = self.add('PendingOnly', status='uncurated', pending=secret)
        bind(self.other, self.catalog, 'Viewer')
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        _, ungrouped = self.sections(resp)
        self.assertEqual(ungrouped, [item])
        self.assertTrue(ungrouped[0].is_status_only)
        self.assertEqual(ungrouped[0].meta, {})
        self.assertContains(resp, 'Uncurated')
        self.assertNotContains(resp, 'Status only')
        self.assertContains(resp, 'k-status-private')
        self.assertContains(resp, '</i>Private</span>')
        self.assertContains(resp, 'PendingOnly')  # master name, never pending metadata
        self.assertNotContains(resp, 'PendingOnlyName')
        self.assertNotContains(resp, 'PENDINGBODYTEXT')

    def test_status_only_row_hidden_from_viewer_of_public_catalog_without_binding(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.add('PendingOnly', status='uncurated', pending=meta('PendingOnly'))
        self.client.force_login(self.other)
        _, ungrouped = self.sections(self.client.get(self.url))
        self.assertEqual(ungrouped, [])
        self.client.logout()
        _, ungrouped = self.sections(self.client.get(self.url))
        self.assertEqual(ungrouped, [])

    def test_anonymous_sees_only_approved_public_live_items(self):
        self.catalog.is_public = True
        self.catalog.save()
        shown = self.add('Shown', live=meta('Shown'), approved_public=True)
        self.add('NotApproved', live=meta('NotApproved'))
        resp = self.client.get(self.url)
        _, ungrouped = self.sections(resp)
        self.assertEqual(ungrouped, [shown])
        self.assertNotContains(resp, 'Published')  # no status chips for anonymous

    def test_browse_search_ignores_pending(self):
        self.add('Item', status='in_curation', live=meta('Item'),
                 pending=meta('Item', description='SECRETPENDINGWORD'))
        self.client.force_login(self.owner)  # catalog admin: can see pending elsewhere
        resp = self.client.get(self.url + '?q=secretpendingword')
        self.assertEqual(self.sections(resp)[1], [])
        self.assertNotContains(resp, 'SECRETPENDINGWORD')
        self.assertEqual(len(self.sections(self.client.get(self.url + '?q=desc'))[1]), 1)

    def test_search_on_status_only_row_matches_name_only(self):
        self.add('Hidden Name', status='uncurated',
                 pending=meta('x', description='SECRETPENDINGWORD'))
        self.client.force_login(self.owner)
        self.assertEqual(len(self.sections(self.client.get(self.url + '?q=hidden'))[1]), 1)
        self.assertEqual(self.sections(self.client.get(self.url + '?q=secretpendingword'))[1], [])

    def test_type_filter_and_options_use_live_metadata_only(self):
        self.add('A', live=meta('A', 'Capacity Expansion'),
                 status='in_curation', pending=meta('A', 'PendingType'))
        self.add('B', live=meta('B', 'Production Cost'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url + '?type=Production+Cost')
        self.assertEqual(resp.context['all_types'], ['Capacity Expansion', 'Production Cost'])
        self.assertEqual([i.display_name for i in self.sections(resp)[1]], ['B'])
        resp = self.client.get(self.url + '?type=PendingType')
        self.assertEqual(self.sections(resp)[1], [])

    def test_status_filter_uses_the_displayed_status(self):
        self.add('Live', live=meta('Live'))
        self.add('Waiting', status='uncurated', pending=meta('Waiting'))
        self.add('Working', status='in_curation', pending=meta('Working'))
        # An update under review on a live copy still displays as Published.
        self.add('Updating', status='in_curation', live=meta('Updating'), pending=meta('Updating'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual([o['value'] for o in resp.context['status_options']],
                         ['uncurated', 'in_curation', 'published'])
        resp = self.client.get(self.url + '?status=published')
        self.assertEqual(sorted(i.display_name for i in self.sections(resp)[1]), ['Live', 'Updating'])
        resp = self.client.get(self.url + '?status=uncurated&status=in_curation')
        self.assertEqual(sorted(i.display_name for i in self.sections(resp)[1]), ['Waiting', 'Working'])
        self.assertEqual(resp.context['active_filter_count'], 2)

    def test_visibility_filter_and_not_public_badge(self):
        self.add('Pub', live=meta('Pub'), approved_public=True)
        self.add('Priv', live=meta('Priv'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual([o['value'] for o in resp.context['visibility_options']], ['public', 'not_public'])
        self.assertContains(resp, '</i>Private</span>')
        self.assertContains(resp, 'fa-globe me-1" aria-hidden="true"></i>Public</span>')
        resp = self.client.get(self.url + '?visibility=not_public')
        self.assertEqual([i.display_name for i in self.sections(resp)[1]], ['Priv'])
        resp = self.client.get(self.url + '?visibility=public')
        self.assertEqual([i.display_name for i in self.sections(resp)[1]], ['Pub'])
        self.assertEqual(resp.context['active_filter_count'], 1)

    def test_visibility_facet_is_offered_even_when_all_items_share_one_value(self):
        self.add('Priv', live=meta('Priv'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual([o['value'] for o in resp.context['visibility_options']], ['public', 'not_public'])
        self.assertContains(resp, 'name="visibility"')

    def test_visibility_facet_is_not_offered_to_anonymous_visitors(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.add('Pub', live=meta('Pub'), approved_public=True)
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['visibility_options'], [])

    def test_status_facet_offers_every_status_even_when_only_one_is_visible(self):
        self.add('Live', live=meta('Live'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual([(o['value'], o['label']) for o in resp.context['status_options']],
                         [('uncurated', 'Uncurated'), ('in_curation', 'In Curation'),
                          ('published', 'Published')])
        self.assertContains(resp, 'name="status"')

    def test_status_facet_is_not_offered_to_anonymous_visitors(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.add('Pub', live=meta('Pub'), approved_public=True)
        self.assertEqual(self.client.get(self.url).context['status_options'], [])

    def test_type_filter_list_scrolls(self):
        self.add('A', live=meta('A', type='TypeA'))
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url), 'class="filter-scroll"')

    def test_group_scoped_curator_sees_other_groups_pending_as_status_only(self):
        other_group = make_group(self.catalog, 'Group2', order=2)
        own = self.add('Own', status='uncurated', group=self.group, pending=meta('Own'))
        other = self.add('Other', status='uncurated', group=other_group,
                         pending=meta('Other', description='OTHERPENDING'))
        bind(self.other, self.group, 'Curator')
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        gw, _ = self.sections(resp)
        self.assertEqual(gw['Group1'], [own])
        self.assertEqual(gw['Group2'], [other])
        self.assertTrue(gw['Group2'][0].is_status_only)
        self.assertNotContains(resp, 'OTHERPENDING')


class CatalogBrowsePendingDescriptionTests(BrowseBase):
    """Status-only cards show the pending description only to viewers allowed to see
    pending content (the item's Curators, catalog Admins, superusers)."""

    def test_catalog_admin_sees_pending_description_in_grid_and_list(self):
        self.add('Pending', status='uncurated',
                 pending=meta('Pending', description='PENDINGDESC'))
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url), 'PENDINGDESC')
        self.assertContains(self.client.get(self.url + '?view=list'), 'PENDINGDESC')

    def test_superuser_sees_pending_description(self):
        self.add('Pending', status='in_curation', pending=meta('Pending', description='PENDINGDESC'))
        self.other.is_superuser = True
        self.other.save(update_fields=['is_superuser'])
        self.client.force_login(self.other)
        self.assertContains(self.client.get(self.url), 'PENDINGDESC')

    def test_group_curator_sees_own_group_pending_description_only(self):
        other_group = make_group(self.catalog, 'Group2', order=2)
        self.add('Own', status='uncurated', group=self.group,
                 pending=meta('Own', description='OWNPENDING'))
        self.add('Other', status='uncurated', group=other_group,
                 pending=meta('Other', description='OTHERPENDING'))
        self.add('Loose', status='uncurated', pending=meta('Loose', description='LOOSEPENDING'))
        bind(self.other, self.group, 'Curator')
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertContains(resp, 'OWNPENDING')
        self.assertNotContains(resp, 'OTHERPENDING')
        self.assertNotContains(resp, 'LOOSEPENDING')

    def test_ungrouped_curator_sees_ungrouped_pending_description_only(self):
        self.add('Grouped', status='uncurated', group=self.group,
                 pending=meta('Grouped', description='GROUPEDPENDING'))
        self.add('Loose', status='uncurated', pending=meta('Loose', description='LOOSEPENDING'))
        bind(self.other, self.catalog.ungrouped_scope, 'Curator')
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertContains(resp, 'LOOSEPENDING')
        self.assertNotContains(resp, 'GROUPEDPENDING')

    def test_live_item_shows_live_description_not_pending(self):
        self.add('Item', status='in_curation', live=meta('Item', description='LIVEDESC'),
                 pending=meta('Item', description='NEWPENDINGDESC'))
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertContains(resp, 'LIVEDESC')
        self.assertNotContains(resp, 'NEWPENDINGDESC')


class CatalogBrowseCardStatusLayoutTest(BrowseBase):
    """Status renders at the bottom of each card, below a divider."""

    def setUp(self):
        super().setUp()
        self.item = self.add('StatusModel', live=meta('StatusModel'), approved_public=True)

    def test_status_badges_absent_for_anonymous(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.assertNotContains(self.client.get(self.url), 'catalog-card-status-divider')
