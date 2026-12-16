from django.contrib.auth.models import AnonymousUser, User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)
from pipes.config.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role



KIND = 'catalog_dataset'
LIST_URL = 'mycatalog_dataset_list'


def meta(name, data_format='parquet', **extra):
    data = {'name': name, 'data_format': data_format, 'description': 'desc'}
    data.update(extra)
    return data


class CatalogDatasetListViewTest(TestCase):
    """Lists read the live copy only (ADR 0029 §9-§10)."""

    def setUp(self):
        make_roles()
        self.url = reverse(LIST_URL)
        self.owner = make_user('owner')
        self.admin = make_user('admin')
        self.stranger = make_user('stranger')
        self.P = make_catalog('Pub', is_public=True, admin=self.admin)
        self.Q = make_catalog('Zq Hidden Cat', is_public=False, admin=self.admin)

    def master(self, name, **kw):
        return make_master(name, kind=KIND, owner=kw.pop('owner', self.owner), **kw)

    def names(self, response):
        return [e.display_name for e in response.context['entries']]

    def test_logged_in_list_shows_one_row_per_master_with_chips(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha'), approved_public=True)
        make_catalog_item(self.Q, e, 'uncurated', pending=meta('Alpha'))
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        entries = response.context['entries']
        self.assertEqual([x.pk for x in entries], [e.pk])
        chips = entries[0].chips
        self.assertEqual([c['catalog_name'] for c in chips], ['Pub', 'Zq Hidden Cat'])
        self.assertEqual(
            {c['catalog_name']: c['status_label'] for c in chips},
            {'Zq Hidden Cat': 'Uncurated', 'Pub': 'Published'})
        self.assertTrue(entries[0].approved_public)
        self.assertContains(response, 'Uncurated')
        self.assertContains(response, '<span class="badge-pill badge-public">Public</span>')
        self.assertNotContains(response, 'Approved public')

    def test_entity_bound_owner_sees_master_metadata_and_master_link(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha'))
        self.client.force_login(self.owner)
        entry = self.client.get(self.url).context['entries'][0]
        self.assertEqual(entry.link_url, reverse('mycatalog_dataset_master', args=[e.pk]))

    def test_row_links_to_copy_when_not_entity_bound_and_single_chip(self):
        e = self.master('Alpha')
        item = make_catalog_item(self.P, e, 'published', live=meta('Alpha'))
        self.client.force_login(self.stranger)
        entry = self.client.get(self.url).context['entries'][0]
        self.assertEqual(entry.link_url, reverse('mycatalog_dataset_detail', args=[item.pk]))

    def test_row_links_to_master_when_not_bound_and_several_chips(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha'))
        other = make_catalog('Pub2', is_public=True)
        make_catalog_item(other, e, 'published', live=meta('Alpha'))
        self.client.force_login(self.stranger)
        entry = self.client.get(self.url).context['entries'][0]
        self.assertEqual(len(entry.chips), 2)
        self.assertEqual(entry.link_url, reverse('mycatalog_dataset_master', args=[e.pk]))

    def test_unbound_row_shows_live_metadata_not_master(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('LiveAlpha'))
        self.client.force_login(self.stranger)
        self.assertEqual(self.names(self.client.get(self.url)), ['LiveAlpha'])

    def test_anonymous_is_redirected_to_login(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha'), approved_public=True)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_search_never_matches_pending_content(self):
        e = self.master('Alpha')
        make_catalog_item(
            self.P, e, 'in_curation', live=meta('Alpha'),
            pending=meta('Alpha', description='SECRETPENDINGWORD'), approved_public=True)
        for user in (self.owner, self.admin, self.stranger):
            self.client.force_login(user)
            response = self.client.get(self.url + '?q=secretpendingword')
            self.assertEqual(response.context['entries'], [], user)
            self.assertNotContains(response, 'SECRETPENDINGWORD')

    def test_search_matches_live_metadata_for_unbound_viewer(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha', description='findme'))
        self.client.force_login(self.stranger)
        self.assertEqual(len(self.client.get(self.url + '?q=FINDME').context['entries']), 1)

    def test_filter_options_and_filter(self):
        a = self.master('Alpha')
        b = self.master('Beta')
        make_catalog_item(self.P, a, 'published', live=meta('Alpha', data_format='parquet'))
        make_catalog_item(self.P, b, 'published', live=meta('Beta', data_format='csv'))
        self.client.force_login(self.stranger)
        response = self.client.get(self.url + '?format=csv')
        self.assertEqual(response.context['all_formats'], sorted(['parquet', 'csv']))
        self.assertEqual(response.context['active_format'], 'csv')
        self.assertEqual(self.names(response), ['Beta'])
        self.assertEqual(response.context['total_count'], 2)
        self.assertEqual(response.context['filtered_count'], 1)

    def test_entries_sorted_alphabetically_when_asked(self):
        for n in ('zebra', 'Apple', 'mango'):
            make_catalog_item(self.P, self.master(n), 'published', live=meta(n))
        self.client.force_login(self.stranger)
        self.assertEqual(self.names(self.client.get(self.url + '?sort=name&dir=asc')),
                         ['Apple', 'mango', 'zebra'])

    def test_status_only_copy_hidden_from_unbound_visible_to_bound(self):
        e = self.master('Alpha')
        make_catalog_item(self.Q, e, 'uncurated', pending=meta('Alpha'))
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(self.url).context['entries'], [])
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(self.names(response), ['Alpha'])
        self.assertEqual(response.context['entries'][0].chips[0]['status'], 'uncurated')

    def test_master_with_no_visible_copy_hidden_from_unbound_visible_to_owner(self):
        e = self.master('Lonely')
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(self.url).context['entries'], [])
        self.client.force_login(self.owner)
        entry = self.client.get(self.url).context['entries'][0]
        self.assertEqual(entry.pk, e.pk)
        self.assertEqual(entry.chips, [])
        self.assertContains(self.client.get(self.url), 'Not added to any catalog yet')

    def test_private_catalog_name_not_rendered_for_anonymous_or_unbound_user(self):
        e = self.master('Alpha')
        make_catalog_item(self.P, e, 'published', live=meta('Alpha'), approved_public=True)
        make_catalog_item(self.Q, e, 'published', live=meta('Alpha'), approved_public=True)
        self.client.force_login(self.stranger)
        self.assertNotContains(self.client.get(self.url), 'Zq Hidden Cat')

    def test_query_count_does_not_grow_with_rows(self):
        def count():
            self.client.force_login(self.stranger)
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(self.url)
            return len(ctx)
        make_catalog_item(self.P, self.master('n0'), 'published', live=meta('n0'))
        few = count()
        for i in range(1, 8):
            make_catalog_item(self.P, self.master(f'n{i}'), 'published', live=meta(f'n{i}'))
        self.assertEqual(count(), few)

    def test_list_and_grid_modes_render(self):
        e = self.master('Alpha')
        item = make_catalog_item(self.P, e, 'published', live=meta('Alpha'))
        self.client.force_login(self.stranger)
        for mode in ('list', 'grid'):
            response = self.client.get(self.url + f'?view={mode}')
            self.assertEqual(response.context['view_mode'], mode)
            self.assertContains(response, reverse('mycatalog_dataset_detail', args=[item.pk]))
        self.assertEqual(self.client.get(self.url + '?view=bogus').context['view_mode'], 'list')

    # ---- default order, sortable columns and pagination ----

    def test_default_order_is_newest_first(self):
        from datetime import timedelta
        from django.utils import timezone
        now = timezone.now()
        for age, n in ((3, 'oldest'), (1, 'newest'), (2, 'middle')):
            e = self.master(n)
            type(e).objects.filter(pk=e.pk).update(created_at=now - timedelta(days=age))
            make_catalog_item(self.P, e, 'published', live=meta(n))
        self.client.force_login(self.stranger)
        self.assertEqual(self.names(self.client.get(self.url)), ['newest', 'middle', 'oldest'])
        self.assertEqual(self.names(self.client.get(self.url + '?sort=created&dir=asc')),
                         ['oldest', 'middle', 'newest'])

    def test_sort_by_name_and_direction(self):
        for n in ('zebra', 'Apple', 'mango'):
            make_catalog_item(self.P, self.master(n), 'published', live=meta(n))
        self.client.force_login(self.stranger)
        self.assertEqual(self.names(self.client.get(self.url + '?sort=name&dir=desc')),
                         ['zebra', 'mango', 'Apple'])

    def test_unknown_sort_falls_back_to_newest_first(self):
        for n in ('a1', 'b2'):
            make_catalog_item(self.P, self.master(n), 'published', live=meta(n))
        self.client.force_login(self.stranger)
        resp = self.client.get(self.url + '?sort=__class__&dir=sideways')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual((resp.context['sort'], resp.context['direction']), ('created', 'desc'))

    def test_header_links_flip_direction_and_keep_the_filters(self):
        make_catalog_item(self.P, self.master('a1'), 'published', live=meta('a1'))
        self.client.force_login(self.stranger)
        resp = self.client.get(self.url + '?sort=name&dir=asc&q=a1')
        link = resp.context['sort_links']['name']
        self.assertTrue(link['active'])
        self.assertIn('sort=name', link['url'])
        self.assertIn('dir=desc', link['url'])
        self.assertIn('q=a1', link['url'])
        self.assertNotIn('page=', link['url'])
        self.assertContains(resp, 'aria-sort="ascending"')

    def test_pagination_splits_a_long_list_and_clamps_bad_pages(self):
        from pipes.catalog.helpers.list_entries import PAGE_SIZE
        total = PAGE_SIZE + 5
        for i in range(total):
            n = f'item{i:03d}'
            make_catalog_item(self.P, self.master(n), 'published', live=meta(n))
        self.client.force_login(self.stranger)
        first = self.client.get(self.url + '?sort=name&dir=asc')
        self.assertEqual(len(first.context['entries']), PAGE_SIZE)
        self.assertEqual(first.context['page']['pages'], 2)
        self.assertEqual(first.context['page']['total'], total)
        self.assertEqual(first.context['total_count'], total)
        self.assertContains(first, f'Showing 1&ndash;{PAGE_SIZE} of {total}')
        second = self.client.get(self.url + '?sort=name&dir=asc&page=2')
        self.assertEqual(len(second.context['entries']), 5)
        self.assertEqual(self.names(second)[0], f'item{PAGE_SIZE:03d}')
        self.assertIn('sort=name', first.context['page']['next_url'])
        for bad in ('0', '-3', '999', 'abc', ''):
            resp = self.client.get(self.url + '?page=' + bad)
            self.assertEqual(resp.status_code, 200, bad)
        self.assertEqual(self.client.get(self.url + '?page=999').context['page']['number'], 2)

    def test_single_page_shows_no_page_links(self):
        make_catalog_item(self.P, self.master('only'), 'published', live=meta('only'))
        self.client.force_login(self.stranger)
        resp = self.client.get(self.url)
        self.assertNotContains(resp, 'aria-label="Pagination"')
        self.assertContains(resp, 'Showing 1&ndash;1 of 1')


class CatalogDatasetListConfigsInFlightTests(TestCase):
    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='flight_user', password='pass')

    def _bind(self, user, record, role):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=role)

    def test_draft_config_appears_in_configs_in_flight(self):
        record = ConfigRecord.objects.create(
            name='wind-draft', data='{"catalog_datasets": [{"name": "Wind Data 2030"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight']
        self.assertEqual(len(flight), 1)
        self.assertEqual(flight[0]['config'].pk, record.pk)
        self.assertEqual(flight[0]['model_names'], ['Wind Data 2030'])
        self.assertTrue(flight[0]['can_edit'])

    def test_config_created_via_myproject_route_still_appears(self):
        """Post-Task-7, the catalog list pages' "+ New" button points at
        myproject_config_record_create, so ConfigRecordCreateView always stores
        is_catalog=False for new catalog_model/catalog_dataset configs.
        _configs_in_flight must not depend on is_catalog=True — context_kind
        alone is sufficient to scope these records (see Task 7 ruling)."""
        record = ConfigRecord.objects.create(
            name='wind-via-myproject', data='{"catalog_datasets": [{"name": "Wind Data 2031"}]}',
            format='JSON', family='default', is_catalog=False,
            context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight']
        self.assertEqual(len(flight), 1)
        self.assertEqual(flight[0]['config'].pk, record.pk)

    def test_submitted_config_does_not_appear(self):
        record = ConfigRecord.objects.create(
            name='wind-submitted', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.SUBMITTED,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_model_context_kind_does_not_appear_on_dataset_page(self):
        record = ConfigRecord.objects.create(
            name='model-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_unbound_user_does_not_see_others_draft(self):
        other = User.objects.create_user(username='owner2', password='pass')
        record = ConfigRecord.objects.create(
            name='private-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(other, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_viewer_role_cannot_edit(self):
        record = ConfigRecord.objects.create(
            name='viewer-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.viewer_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertFalse(response.context['configs_in_flight'][0]['can_edit'])

    def test_unparseable_config_falls_back_to_record_name_without_erroring(self):
        record = ConfigRecord.objects.create(
            name='broken-draft', data='{not valid', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        flight = response.context['configs_in_flight'][0]
        self.assertEqual(flight['model_names'], ['broken-draft'])
        self.assertTrue(flight['parse_failed'])

    def test_empty_draft_is_not_flagged_as_parse_failure(self):
        record = ConfigRecord.objects.create(
            name='empty-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight'][0]
        self.assertEqual(flight['model_names'], ['empty-draft'])
        self.assertFalse(flight['parse_failed'])

    def test_duplicate_model_name_across_two_configs_yields_two_entries(self):
        """Rowspan grouping is per-ConfigRecord, not per-name: two distinct
        ConfigRecords that happen to contain the same dataset name must each
        produce their own entry in configs_in_flight, not be merged."""
        record1 = ConfigRecord.objects.create(
            name='config-a', data='{"catalog_datasets": [{"name": "Same Name"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        record2 = ConfigRecord.objects.create(
            name='config-b', data='{"catalog_datasets": [{"name": "Same Name"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record1, self.contributor_role)
        self._bind(self.user, record2, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight']
        self.assertEqual(len(flight), 2)
        pks = {entry['config'].pk for entry in flight}
        self.assertEqual(pks, {record1.pk, record2.pk})
        self.assertTrue(all(entry['model_names'] == ['Same Name'] for entry in flight))




class CatalogDatasetDraftConfigPaginationTests(TestCase):
    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.role = make_role('Contributor', 2)
        self.user = User.objects.create_user(username='draft_pager', password='pass')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        for i in range(25):
            record = ConfigRecord.objects.create(
                name=f'draft-{i:02d}',
                data='{"catalog_datasets": [{"name": "A%d"}, {"name": "B%d"}]}' % (i, i),
                format='JSON', family='default', context_kind='catalog_dataset',
                status=ConfigRecord.Status.DRAFT,
            )
            UserResourceBinding.objects.create(
                user=self.user, content_type=ct, object_id=record.pk, role=self.role)
        self.client.force_login(self.user)

    def test_first_page_holds_ten_configs_whole(self):
        response = self.client.get(self.url)
        self.assertEqual(len(response.context["configs_in_flight"]), 15)
        self.assertEqual(response.context['draft_page']['total'], 25)
        self.assertEqual(response.context['draft_page']['pages'], 2)
        self.assertTrue(all(len(f['model_names']) == 2 for f in response.context['configs_in_flight']))

    def test_second_page_holds_the_rest(self):
        response = self.client.get(self.url, {'draft_page': 2})
        self.assertEqual(len(response.context["configs_in_flight"]), 10)

    def test_bad_page_number_falls_back(self):
        response = self.client.get(self.url, {'draft_page': 'x'})
        self.assertEqual(response.context['draft_page']['number'], 1)
        response = self.client.get(self.url, {'draft_page': 99})
        self.assertEqual(response.context['draft_page']['number'], 2)

    def test_submitted_pagination_keeps_draft_page(self):
        response = self.client.get(self.url, {'draft_page': 2})
        self.assertContains(response, 'Showing 16&ndash;25 of 25')


class CatalogDatasetListTemplateRenderTests(TestCase):
    def test_page_renders_configs_in_flight_and_inventory_sections(self):
        self.contributor_role = make_role('Contributor', 2)
        user = User.objects.create_user(username='render_user', password='pass')
        record = ConfigRecord.objects.create(
            name='render-draft', data='{"catalog_datasets": [{"name": "Render Dataset"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=self.contributor_role)
        self.client.force_login(user)
        response = self.client.get(reverse('mycatalog_dataset_list'))
        self.assertContains(response, 'Draft Configs')
        self.assertContains(response, 'Submitted Configs')
        self.assertContains(response, 'Render Dataset')

    def test_parse_failed_config_shows_unable_to_parse_indicator(self):
        self.contributor_role = make_role('Contributor', 2)
        user = User.objects.create_user(username='render_broken_user', password='pass')
        record = ConfigRecord.objects.create(
            name='broken-render', data='{not valid', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=self.contributor_role)
        self.client.force_login(user)
        response = self.client.get(reverse('mycatalog_dataset_list'))
        self.assertContains(response, 'Unable to parse')
