from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.utils import get_curation_chips
from pipes.domain.models import Entity, EntityVersion


class GetCurationChipsTests(TestCase):
    def _make_item(self, name):
        entity = Entity.objects.create(family='default', kind='catalog_model', name=name)
        version = EntityVersion.objects.create(entity=entity, version=1, metadata={'name': name})
        return CatalogItem.objects.create(entity=entity, entity_version=version)

    def test_no_catalog_membership_returns_empty_list(self):
        item = self._make_item('m1')
        self.assertEqual(get_curation_chips(item), [])

    def test_single_catalog_returns_one_chip(self):
        item = self._make_item('m2')
        catalog = Catalog.objects.create(name='Grid Modernization')
        CatalogCurationItem.objects.create(catalog=catalog, item=item, status=CatalogCurationItem.Status.CURATED)
        chips = get_curation_chips(item)
        self.assertEqual(len(chips), 1)
        self.assertEqual(chips[0]['catalog_name'], 'Grid Modernization')
        self.assertEqual(chips[0]['status'], 'curated')
        self.assertEqual(chips[0]['status_label'], 'Curated')

    def test_multiple_catalogs_ordered_by_name(self):
        item = self._make_item('m3')
        cat_b = Catalog.objects.create(name='B Catalog')
        cat_a = Catalog.objects.create(name='A Catalog')
        CatalogCurationItem.objects.create(catalog=cat_b, item=item, status=CatalogCurationItem.Status.UNCURATED)
        CatalogCurationItem.objects.create(catalog=cat_a, item=item, status=CatalogCurationItem.Status.IN_CURATION)
        chips = get_curation_chips(item)
        self.assertEqual([c['catalog_name'] for c in chips], ['A Catalog', 'B Catalog'])
