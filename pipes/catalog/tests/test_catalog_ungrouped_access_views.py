from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogUngroupedScope


class CatalogUngroupedScopeModelTest(TestCase):
    def test_one_scope_per_catalog_and_str(self):
        catalog = Catalog.objects.create(name='Cat Z')
        scope = CatalogUngroupedScope.objects.create(catalog=catalog)
        self.assertEqual(str(scope), 'Cat Z / Ungrouped')
        self.assertEqual(catalog.ungrouped_scope, scope)

    def test_second_scope_for_same_catalog_rejected(self):
        catalog = Catalog.objects.create(name='Cat Y')
        CatalogUngroupedScope.objects.create(catalog=catalog)
        with self.assertRaises(Exception):
            CatalogUngroupedScope.objects.create(catalog=catalog)
