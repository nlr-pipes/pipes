"""Optional `logo_url` metadata field on catalog model and dataset schemas."""
import os
import tomllib

from django.conf import settings
from django.test import TestCase
from pydantic import ValidationError

from pipes.family.helpers.metadata_form import build_metadata_form_fields
from pipes.family.utils import get_catalog_schema_class

EXAMPLES = os.path.join(settings.BASE_DIR, 'example-data')

CASES = [
    ('default', 'catalog_model', 'catalog-models/reeds_single_catalog_model.toml', 'catalog_models'),
    ('gsc', 'catalog_model', 'catalog-models/reeds_single_catalog_model_gsc.toml', 'catalog_models'),
    ('default', 'catalog_dataset',
     'catalog-datasets/wecc_capacity_portfolio_single_catalog_dataset.toml', 'catalog_datasets'),
    ('gsc', 'catalog_dataset',
     'catalog-datasets/wecc_capacity_portfolio_single_catalog_dataset_gsc.toml', 'catalog_datasets'),
]


def base(path, key):
    with open(os.path.join(EXAMPLES, path), 'rb') as fh:
        data = dict(tomllib.load(fh)[key][0])
    data.pop('logo_url', None)
    return data


class CatalogLogoFieldTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        Family.objects.get_or_create(
            name='gsc',
            defaults={'display_name': 'GSC', 'version': '0.1.0',
                      'validator': 'pipes.family.contrib.gsc.validators.GscValidator'})

    def each(self):
        for family, kind, path, key in CASES:
            with self.subTest(family=family, kind=kind):
                yield get_catalog_schema_class(family, kind), base(path, key)

    def test_logo_optional(self):
        for schema, data in self.each():
            self.assertIsNone(schema.model_validate(data).logo_url)

    def test_logo_accepts_https_url(self):
        for schema, data in self.each():
            data['logo_url'] = 'https://example.org/logo.png'
            self.assertEqual(schema.model_validate(data).logo_url, 'https://example.org/logo.png')

    def test_logo_blank_becomes_none(self):
        for schema, data in self.each():
            for blank in ('', '   '):
                data['logo_url'] = blank
                self.assertIsNone(schema.model_validate(data).logo_url)

    def test_logo_rejects_ftp_and_javascript_urls(self):
        for schema, data in self.each():
            for bad in ('ftp://example.org/a.png', 'javascript:alert(1)'):
                data['logo_url'] = bad
                with self.assertRaises(ValidationError):
                    schema.model_validate(data)

    def test_logo_rejects_over_2048_chars(self):
        for schema, data in self.each():
            data['logo_url'] = 'https://example.org/' + 'a' * 2048
            with self.assertRaises(ValidationError):
                schema.model_validate(data)

    def test_form_shows_logo_text_input(self):
        for schema, data in self.each():
            fields = build_metadata_form_fields(data, schema)['fields']
            match = [f for f in fields if f['name'] == 'logo_url']
            self.assertEqual(len(match), 1)
            self.assertEqual(match[0]['widget'], 'text')
