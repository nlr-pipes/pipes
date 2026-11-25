"""`authors` is optional on catalog models and datasets in every family: a config
file and an item-page save both accept an empty or missing authors list."""
import os
import tomllib

from django.conf import settings
from django.test import TestCase

from pipes.family.contrib.default.validators.CatalogDatasetValidator import (
    CatalogDatasetValidator as DefaultDatasetValidator,
)
from pipes.family.contrib.default.validators.CatalogModelValidator import CatalogModelValidator
from pipes.family.contrib.ifac.validators.CatalogDatasetValidator import (
    CatalogDatasetValidator as IfacDatasetValidator,
)
from pipes.family.contrib.ifac.validators.CatalogToolValidator import CatalogToolValidator
from pipes.family.helpers.metadata_form import build_metadata_form_fields

EXAMPLES = os.path.join(settings.BASE_DIR, 'example-data')

CASES = [
    (CatalogModelValidator, 'catalog-models/reeds_single_catalog_model.toml', 'catalog_models'),
    (CatalogToolValidator, 'catalog-models/reeds_single_catalog_model_ifac.toml', 'catalog_models'),
    (DefaultDatasetValidator, 'catalog-datasets/wecc_capacity_portfolio_single_catalog_dataset.toml',
     'catalog_datasets'),
    (IfacDatasetValidator, 'catalog-datasets/wecc_capacity_portfolio_single_catalog_dataset_ifac.toml',
     'catalog_datasets'),
]


def example(path, key):
    with open(os.path.join(EXAMPLES, path), 'rb') as fh:
        return tomllib.load(fh)[key][0]


class CatalogAuthorsOptionalTests(TestCase):
    def test_validators_accept_empty_and_missing_authors(self):
        for validator_class, path, key in CASES:
            for authors in ([], None):
                with self.subTest(validator=validator_class.__name__, authors=authors):
                    data = example(path, key)
                    self.assertIn('authors', data)  # the example carries authors to drop
                    if authors is None:
                        del data['authors']
                    else:
                        data['authors'] = authors
                    validator = validator_class(data)
                    self.assertTrue(validator.validate(), validator.errors)

    def test_edit_form_does_not_mark_authors_required(self):
        for validator_class, path, key in CASES:
            with self.subTest(validator=validator_class.__name__):
                descriptors = build_metadata_form_fields(example(path, key), validator_class.SCHEMA_CLASS)
                authors = next(d for d in descriptors['fields'] if d['name'] == 'authors')
                self.assertFalse(authors['required'])
