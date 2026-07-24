from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogItem
from pipes.catalog.utils import get_visible_catalog_items
from pipes.domain.models import Entity, EntityVersion


def make_item(name='test', status=CatalogItem.Status.UNCURATED, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, status=status, created_by=user)


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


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


class GetVisibleCatalogItemsCuratedOnlyTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.curated = make_item('curated', status=CatalogItem.Status.CURATED)
        self.pending = make_item('pending', status=CatalogItem.Status.UNCURATED)
        self.in_curation = make_item('in_curation', status=CatalogItem.Status.IN_CURATION)
        make_public_catalog([self.curated, self.pending, self.in_curation])

    def test_curated_only_true_hides_noncurated(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=True)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
        self.assertNotIn(self.in_curation.pk, pks)

    def test_curated_only_false_shows_all(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertIn(self.pending.pk, pks)
        self.assertIn(self.in_curation.pk, pks)

    def test_default_is_curated_only(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_anonymous_user_sees_only_curated(self):
        from django.contrib.auth.models import AnonymousUser
        anon = AnonymousUser()
        qs = get_visible_catalog_items(anon, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
