from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_item(name='test', status=CatalogItem.Status.UNCURATED, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, status=status, created_by=user)


class CatalogItemStatusFieldTest(TestCase):

    def test_default_status_is_uncurated(self):
        e = Entity.objects.create(family='default', kind='catalog_model', name='x')
        ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={})
        item = CatalogItem.objects.create(entity=e, entity_version=ev)
        self.assertEqual(item.status, CatalogItem.Status.UNCURATED)

    def test_can_set_in_curation(self):
        item = make_item(status=CatalogItem.Status.IN_CURATION)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.IN_CURATION)

    def test_can_set_curated(self):
        item = make_item(status=CatalogItem.Status.CURATED)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.CURATED)
