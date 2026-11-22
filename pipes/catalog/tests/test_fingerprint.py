import re

from django.core.exceptions import ValidationError
from django.test import TestCase

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.tests.factories import (
    make_catalog, make_catalog_item, make_group, make_master, make_user,
)


class FingerprintTest(TestCase):

    def test_fingerprint_is_key_order_independent(self):
        self.assertEqual(
            metadata_fingerprint({'a': 1, 'b': 2}),
            metadata_fingerprint({'b': 2, 'a': 1}),
        )

    def test_fingerprint_differs_on_value_change(self):
        self.assertNotEqual(
            metadata_fingerprint({'a': 1}), metadata_fingerprint({'a': 2}),
        )

    def test_fingerprint_of_none_is_empty_string(self):
        self.assertEqual(metadata_fingerprint(None), '')

    def test_fingerprint_is_64_hex_chars(self):
        self.assertTrue(re.fullmatch(r'[0-9a-f]{64}', metadata_fingerprint({'a': 1})))


class CatalogItemModelTest(TestCase):

    def test_catalog_item_clean_rejects_group_from_other_catalog(self):
        owner = make_user('owner')
        cat_a = make_catalog('A', admin=owner)
        cat_b = make_catalog('B', admin=owner)
        group_b = make_group(cat_b, 'G')
        entity = make_master('m', owner=owner)
        item = make_catalog_item(cat_a, entity)
        item.group = group_b
        with self.assertRaises(ValidationError):
            item.clean()

    def test_factory_make_catalog_item_defaults_pending_from_master(self):
        owner = make_user('owner')
        cat = make_catalog('A', admin=owner)
        entity = make_master('m', owner=owner)
        item = make_catalog_item(cat, entity)
        self.assertEqual(item.pending_metadata, entity.current_version.metadata)
        self.assertEqual(
            item.pending_fingerprint,
            metadata_fingerprint(entity.current_version.metadata),
        )
        self.assertTrue(item.has_pending)
        self.assertFalse(item.has_live)
