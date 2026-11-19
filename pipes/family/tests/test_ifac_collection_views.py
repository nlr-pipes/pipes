from django.test import TestCase

from pipes.family.models import Family
from pipes.family.helpers.schema_collections import walk_collection_view
from pipes.family.contrib.ifac.schemas.catalog_tool import ToolSchema
from pipes.family.contrib.ifac.collection_views import extract_catalog_data_example_row
from pipes.family.utils import get_collection_view_extractor

VIEW = 'catalog_data_examples'


def _meta(inputs=None, outputs=None):
    return {'inputs': inputs or [], 'outputs': outputs or []}


def _gdd(examples, **overrides):
    base = {'name': 'Load Forecast Data', 'description': 'd', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'private': True, 'NDA': False, 'examples': examples}
    base.update(overrides)
    return base


class ExtractCatalogDataExampleRowTest(TestCase):
    def _rows(self, meta):
        return walk_collection_view(ToolSchema, meta, VIEW, extract_catalog_data_example_row)

    def test_direction_is_positional_not_a_field_on_the_example(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(
            inputs=[{'general_data_description': _gdd([example])}],
            outputs=[{'general_data_description': _gdd([{**example, 'name': 'ex2'}])}],
        )
        rows = self._rows(meta)
        by_name = {r['name']: r['direction'] for r in rows}
        self.assertEqual(by_name, {'ex1': 'input', 'ex2': 'output'})

    def test_category_provider_fall_back_to_general_data_description(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        row = self._rows(meta)[0]
        self.assertEqual(row['category'], 'Load')
        self.assertEqual(row['provider'], 'Utility')

    def test_example_own_category_provider_override_wins(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv',
                   'category': 'Load (specific)', 'provider': 'Awardee'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        row = self._rows(meta)[0]
        self.assertEqual(row['category'], 'Load (specific)')
        self.assertEqual(row['provider'], 'Awardee')

    def test_explicit_false_override_is_not_treated_as_unset(self):
        """Review Focus: the example's own False must win over the gdd's True —
        the rule is 'if not None', not 'if truthy'."""
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv', 'private': False}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])  # gdd.private = True
        row = self._rows(meta)[0]
        self.assertIs(row['private'], False)

    def test_location_type_from_structured_location(self):
        example = {'name': 'ex1', 'version': '1.0',
                   'location': {'system_type': 'S3', 'storage_path': 's3://bucket/key'}}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        row = self._rows(meta)[0]
        self.assertEqual(row['location_type'], 'Location Object')
        self.assertEqual(row['location_display'], 'S3 — s3://bucket/key')

    def test_location_type_from_structured_location_without_system_type(self):
        """Review Focus: a falsy system_type must not leak 'None —' into the display."""
        example = {'name': 'ex1', 'version': '1.0',
                   'location': {'system_type': '', 'storage_path': 's3://bucket/key'}}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_display'], 's3://bucket/key')

    def test_location_type_for_url_string_is_link(self):
        example = {'name': 'ex1', 'version': '1.0',
                   'location': 'https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'Link')

    def test_location_type_for_non_url_string_is_string(self):
        """Review Focus: a genuinely non-URL string must classify as 'String'."""
        example = {'name': 'ex1', 'version': '1.0', 'location': 'shared drive, folder 3'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'String')

    def test_location_type_for_non_http_scheme_is_string(self):
        """Review Focus: a scheme other than http/https is not a 'Link'."""
        example = {'name': 'ex1', 'version': '1.0', 'location': 's3://bucket/key'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'String')

    def test_location_type_when_missing(self):
        """Review Focus: a missing location must resolve to 'Not specified'."""
        example = {'name': 'ex1', 'version': '1.0'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'Not specified')

    def test_data_description_name_is_carried(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['data_description_name'], 'Load Forecast Data')

    def test_missing_gdd_ancestor_returns_none_instead_of_raising(self):
        """A malformed/future ancestor chain must skip the row, never raise."""
        example = {'name': 'ex1', 'version': '1.0'}
        ancestors = [{'schema_class': ToolSchema, 'field_name': 'inputs', 'value': {}}]
        self.assertIsNone(extract_catalog_data_example_row(example, ancestors))
        self.assertIsNone(extract_catalog_data_example_row(example, []))

    def test_missing_direction_ancestor_leaves_direction_unset(self):
        from pipes.family.contrib.ifac.schemas.catalog_tool import GeneralDataDescription
        example = {'name': 'ex1', 'version': '1.0'}
        ancestors = [{'schema_class': GeneralDataDescription, 'field_name': 'general_data_description',
                      'value': _gdd([example])}]
        row = extract_catalog_data_example_row(example, ancestors)
        self.assertIsNotNone(row)
        self.assertIsNone(row['direction'])
        self.assertEqual(row['category'], 'Load')


class GetCollectionViewExtractorTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0',
                                    'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
        )
        Family.objects.get_or_create(
            name='default', defaults={'display_name': 'Default', 'version': '0.1.0',
                                       'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def test_ifac_resolves_the_examples_extractor(self):
        self.assertIs(get_collection_view_extractor('ifac', VIEW), extract_catalog_data_example_row)

    def test_default_family_has_no_extractor_for_this_view(self):
        self.assertIsNone(get_collection_view_extractor('default', VIEW))

    def test_unknown_view_name_returns_none(self):
        self.assertIsNone(get_collection_view_extractor('ifac', 'not_a_real_view'))
