from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.helpers.utils import get_curation_chips
from pipes.domain.models import Entity, EntityVersion


class GetCurationChipsTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(username='su', password='pass', email='su@example.com')

    def _make_item(self, name):
        entity = Entity.objects.create(family='default', kind='catalog_model', name=name)
        version = EntityVersion.objects.create(entity=entity, version=1, metadata={'name': name})
        return CatalogItem.objects.create(entity=entity, entity_version=version)

    def test_no_catalog_membership_returns_empty_list(self):
        item = self._make_item('m1')
        self.assertEqual(get_curation_chips(item, self.superuser), [])

    def test_single_catalog_returns_one_chip(self):
        item = self._make_item('m2')
        catalog = Catalog.objects.create(name='Grid Modernization')
        CatalogCurationItem.objects.create(catalog=catalog, item=item, status=CatalogCurationItem.Status.CURATED)
        chips = get_curation_chips(item, self.superuser)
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
        chips = get_curation_chips(item, self.superuser)
        self.assertEqual([c['catalog_name'] for c in chips], ['A Catalog', 'B Catalog'])

    def test_private_catalog_chip_hidden_from_unbound_user_but_visible_to_superuser(self):
        """Regression for Finding #1 (final review): a private (non-public,
        unbound) catalog's chip must not leak to an anonymous visitor or a
        logged-in-but-unbound user, even though the item has a curation row
        there — but it still renders for a superuser."""
        item = self._make_item('m4')
        private_catalog = Catalog.objects.create(name='Private Catalog', is_public=False)
        CatalogCurationItem.objects.create(
            catalog=private_catalog, item=item, status=CatalogCurationItem.Status.CURATED,
        )
        unbound_user = User.objects.create_user(username='unbound', password='pass')

        self.assertEqual(get_curation_chips(item, AnonymousUser()), [])
        self.assertEqual(get_curation_chips(item, unbound_user), [])

        chips = get_curation_chips(item, self.superuser)
        self.assertEqual([c['catalog_name'] for c in chips], ['Private Catalog'])
