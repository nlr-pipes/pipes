from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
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
        self.url = reverse('catalog_dataset_list')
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

    def test_unlisted_item_not_visible_even_via_entity_binding(self):
        """An item in no Catalog has no CatalogCurationItem row to be curated
        in, so curated_only=True excludes it entirely — even for a user with
        an entity-level binding on it."""
        e, _, item = make_catalog_dataset('private_ds', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['entries']]
        self.assertNotIn(item.pk, pks)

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
