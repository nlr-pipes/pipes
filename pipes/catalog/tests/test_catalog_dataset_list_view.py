from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset(name, data_format='parquet', user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'description': f'Description of {name}',
            'data_format': data_format,
            'version': '1.0',
        },
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    for item in items:
        CatalogCurationItem.objects.update_or_create(
            catalog=cat, item=item,
            defaults={'status': CatalogCurationItem.Status.CURATED},
        )
        CatalogItem.objects.filter(pk=item.pk).update(approved_public=True)
    return cat


class CatalogDatasetListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.url = reverse('mycatalog_dataset_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_sees_items_in_public_catalog(self):
        _, _, pub = make_catalog_dataset('pub_ds')
        _, _, priv = make_catalog_dataset('priv_ds')
        make_public_catalog([pub])

        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_format_filter(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([d1, d2])

        response = self.client.get(self.url + '?format=parquet')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(d1.pk, pks)
        self.assertNotIn(d2.pk, pks)
        self.assertEqual(response.context['active_format'], 'parquet')

    def test_no_filter_shows_all_visible(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        _, _, d3 = make_catalog_dataset('d3', data_format='parquet')
        make_public_catalog([d1, d2, d3])

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_count'], 3)
        self.assertEqual(response.context['filtered_count'], 3)

    def test_all_formats_populated(self):
        _, _, pq = make_catalog_dataset('d1', data_format='parquet')
        _, _, csv = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([pq, csv])

        response = self.client.get(self.url)
        self.assertIn('parquet', response.context['all_formats'])
        self.assertIn('csv', response.context['all_formats'])

    def test_filtered_count_vs_total(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([d1, d2])

        response = self.client.get(self.url + '?format=parquet')
        self.assertEqual(response.context['filtered_count'], 1)
        self.assertEqual(response.context['total_count'], 2)

    def test_unlisted_item_visible_via_entity_binding(self):
        """An item in no Catalog has no CatalogCurationItem row to be curated
        in, but the inventory view now passes curated_only=False — a user
        with an entity-level binding on it still sees it, even though it is
        not curated in any catalog (ADR-driving task: inventory merge)."""
        e, _, item = make_catalog_dataset('private_ds', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_alphabetical_sort(self):
        _, _, z = make_catalog_dataset('zebra')
        _, _, a = make_catalog_dataset('apple')
        make_public_catalog([z, a])

        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names[0], 'apple')
        self.assertEqual(names[1], 'zebra')

    def test_default_view_mode_is_list(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context["view_mode"], "list")

    def test_list_view_mode_from_query_param(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url + '?view=list')
        self.assertEqual(response.context['view_mode'], 'list')

    def test_invalid_view_mode_defaults_to_list(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url + '?view=table')
        self.assertEqual(response.context["view_mode"], "list")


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

    def test_anonymous_user_gets_empty_configs_in_flight_without_error(self):
        ConfigRecord.objects.create(
            name='anon-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['configs_in_flight']), [])


class CatalogDatasetListInventoryVisibilityTests(TestCase):
    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='inv_user', password='pass')

    def test_uncurated_item_visible_to_bound_user(self):
        entity, _, item = make_catalog_dataset('uncurated_ds', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_item_curation_chips_present_on_entry(self):
        entity, _, item = make_catalog_dataset('chip_ds', user=self.user)
        catalog = Catalog.objects.create(name='Grid Mod')
        CatalogCurationItem.objects.create(catalog=catalog, item=item, status=CatalogCurationItem.Status.CURATED)
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_entity, object_id=entity.pk, role=self.admin_role,
        )
        # Chips are now visibility-filtered (Finding #1, final review) — the
        # user must also be able to see the "Grid Mod" catalog itself (not
        # just the underlying entity) for its chip to render.
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_catalog, object_id=catalog.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        entry = next(e for e in response.context['entries'] if e.pk == item.pk)
        self.assertEqual(entry.curation_chips[0]['catalog_name'], 'Grid Mod')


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
        self.assertContains(response, 'Configs in Progress')
        self.assertContains(response, 'Render Dataset')
        self.assertContains(response, 'Inventory')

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


class CatalogDatasetListPrivateCatalogChipLeakTests(TestCase):
    """Regression for Finding #1 (final review): a private catalog's chip
    must not leak to a viewer who can't see that catalog, even when the same
    item is also visible via a public catalog."""

    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.unbound_user = User.objects.create_user(username='unbound_ds', password='pass')

    def test_private_catalog_name_not_rendered_for_anonymous_or_unbound_user(self):
        _, _, item = make_catalog_dataset('dual_ds')
        make_public_catalog([item])
        private_catalog = Catalog.objects.create(name='Secret Program', is_public=False)
        CatalogCurationItem.objects.create(
            catalog=private_catalog, item=item, status=CatalogCurationItem.Status.CURATED,
        )

        for is_logged_in in (False, True):
            if is_logged_in:
                self.client.force_login(self.unbound_user)
            else:
                self.client.logout()
            response = self.client.get(self.url)
            pks = [e.pk for e in response.context['entries']]
            self.assertIn(item.pk, pks, 'item should still show, it is visible via the public catalog')
            self.assertNotContains(response, 'Secret Program')
            entry = next(e for e in response.context['entries'] if e.pk == item.pk)
            chip_catalog_names = {c['catalog_name'] for c in entry.curation_chips}
            self.assertEqual(chip_catalog_names, {'Public'})


class CatalogDatasetListDetailLinkGatingTests(TestCase):
    """Regression for Finding #2 (final review): an Inventory row for an
    uncurated item must render its name as plain text (no link) for a
    non-Curator viewer, since CatalogDatasetDetailView 404s for them, but
    must render a link for a superuser or Curator+."""

    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.admin_role = make_role('Admin', 5)
        self.curator_role = make_role('Curator', 4)
        self.contributor_role = make_role('Contributor', 2)

    def test_uncurated_item_not_linked_for_non_curator_but_linked_for_curator_and_superuser(self):
        entity, _, item = make_catalog_dataset('gated_ds')
        ct_entity = ContentType.objects.get_for_model(Entity)

        contributor = User.objects.create_user(username='contrib_ds', password='pass')
        UserResourceBinding.objects.create(
            user=contributor, content_type=ct_entity, object_id=entity.pk, role=self.contributor_role,
        )
        self.client.force_login(contributor)
        response = self.client.get(self.url)
        detail_url = reverse('mycatalog_dataset_detail', args=[item.pk])
        self.assertNotContains(response, f'href="{detail_url}"')
        entry = next(e for e in response.context['entries'] if e.pk == item.pk)
        self.assertFalse(entry.detail_viewable)

        curator = User.objects.create_user(username='curator_ds', password='pass')
        UserResourceBinding.objects.create(
            user=curator, content_type=ct_entity, object_id=entity.pk, role=self.curator_role,
        )
        self.client.force_login(curator)
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{detail_url}"')
        entry = next(e for e in response.context['entries'] if e.pk == item.pk)
        self.assertTrue(entry.detail_viewable)

        superuser = User.objects.create_superuser(username='su_ds', password='pass', email='su_ds@example.com')
        self.client.force_login(superuser)
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{detail_url}"')
        entry = next(e for e in response.context['entries'] if e.pk == item.pk)
        self.assertTrue(entry.detail_viewable)


class CatalogDatasetListUncuratedPublicCatalogVisibilityTests(TestCase):
    """Regression for Finding #3 (final review): an uncurated item in a
    public catalog must NOT be visible to an authenticated user with no
    actual RBAC binding — public-catalog membership alone no longer grants
    uncurated-item visibility in Inventory. A bound user (or superuser)
    still sees it, per this plan's core feature."""

    def setUp(self):
        self.url = reverse('mycatalog_dataset_list')
        self.admin_role = make_role('Admin', 5)

    def test_unbound_user_does_not_see_uncurated_item_in_public_catalog(self):
        entity, _, item = make_catalog_dataset('uncurated_public_ds')
        public_catalog = Catalog.objects.create(name='Open Catalog', is_public=True)
        public_catalog.items.set([item])
        self.assertTrue(
            CatalogCurationItem.objects.filter(
                catalog=public_catalog, item=item, status=CatalogCurationItem.Status.UNCURATED,
            ).exists()
        )

        unbound_user = User.objects.create_user(username='unbound2_ds', password='pass')
        self.client.force_login(unbound_user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertNotIn(item.pk, pks)

    def test_bound_user_still_sees_uncurated_item_in_public_catalog(self):
        entity, _, item = make_catalog_dataset('uncurated_public_bound_ds')
        public_catalog = Catalog.objects.create(name='Open Catalog 2', is_public=True)
        public_catalog.items.set([item])

        bound_user = User.objects.create_user(username='bound2_ds', password='pass')
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=bound_user, content_type=ct_entity, object_id=entity.pk, role=self.admin_role,
        )
        self.client.force_login(bound_user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_superuser_still_sees_uncurated_item_in_public_catalog(self):
        _, _, item = make_catalog_dataset('uncurated_public_su_ds')
        public_catalog = Catalog.objects.create(name='Open Catalog 3', is_public=True)
        public_catalog.items.set([item])

        superuser = User.objects.create_superuser(username='su2_ds', password='pass', email='su2_ds@example.com')
        self.client.force_login(superuser)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(item.pk, pks)
