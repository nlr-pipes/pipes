from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset(name, data_format='parquet', is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'version': '1.0.0',
            'description': f'Description of {name}',
            'data_format': data_format,
            'location': {},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogDatasetListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_dataset_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        _, _, pub = make_catalog_dataset('pub_ds', is_public=True)
        _, _, priv = make_catalog_dataset('priv_ds', is_public=False)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_context_has_required_keys(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        response = self.client.get(self.url)
        self.assertIn('entries', response.context)
        self.assertIn('all_formats', response.context)
        self.assertIn('active_format', response.context)
        self.assertIn('total_count', response.context)
        self.assertIn('filtered_count', response.context)

    def test_all_formats_contains_unique_formats(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        make_catalog_dataset('d3', data_format='parquet', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(sorted(response.context['all_formats']), ['csv', 'parquet'])

    def test_format_filter_returns_only_matching_entries(self):
        _, _, pq = make_catalog_dataset('d1', data_format='parquet', is_public=True)
        _, _, csv = make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url + '?format=parquet')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pq.pk, pks)
        self.assertNotIn(csv.pk, pks)
        self.assertEqual(response.context['active_format'], 'parquet')

    def test_filtered_count_vs_total_count(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url + '?format=parquet')
        self.assertEqual(response.context['total_count'], 2)
        self.assertEqual(response.context['filtered_count'], 1)

    def test_no_format_filter_returns_all(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(response.context['active_format'], None)
        self.assertEqual(response.context['filtered_count'], 2)

    def test_private_entry_visible_to_owner(self):
        e, ev, entry = make_catalog_dataset('private_ds', is_public=False, user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e_.pk for e_ in response.context['entries']]
        self.assertIn(entry.pk, pks)

    def test_entries_ordered_alphabetically(self):
        make_catalog_dataset('zebra', is_public=True)
        make_catalog_dataset('apple', is_public=True)
        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names, sorted(names))
