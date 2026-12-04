from django.test import TestCase

from pipes.family.models import Family
from pipes.family.helpers.schema_collections import walk_collection_view
from pipes.family.contrib.gsc.schemas.catalog_tool import ToolSchema
from pipes.family.contrib.gsc.collection_views import extract_catalog_data_example_row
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

    def test_extra_fields_carries_schema_spatial_temporal_and_other_remaining_fields(self):
        """Bug fix: the first row-detail implementation only extracted 7
        named fields and silently dropped schema_info/temporal_info/
        spatial_info/sensitivities/relevant_links/previous_version/hash_value.
        These must now flow through generically via `extra_fields`, so a
        future schema field is covered automatically without editing this
        extractor again."""
        example = {
            'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv',
            'previous_version': '0.9', 'hash_value': 'abc123',
            'schema_info': {'format_version': '2.0'},
            'temporal_info': {'extent': '2026-2050', 'fidelity': 'annual'},
            'spatial_info': {'extent': 'CONUS', 'fidelity': 'balancing area'},
            'sensitivities': ['high_load'], 'relevant_links': ['https://x/doc'],
        }
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        extra = self._rows(meta)[0]['extra_fields']
        self.assertEqual(extra['previous_version'], '0.9')
        self.assertEqual(extra['hash_value'], 'abc123')
        self.assertEqual(extra['schema_info'], {'format_version': '2.0'})
        self.assertEqual(extra['temporal_info'], {'extent': '2026-2050', 'fidelity': 'annual'})
        self.assertEqual(extra['spatial_info'], {'extent': 'CONUS', 'fidelity': 'balancing area'})
        self.assertEqual(extra['sensitivities'], ['high_load'])
        self.assertEqual(extra['relevant_links'], ['https://x/doc'])

    def test_extra_fields_excludes_fields_already_shown_elsewhere(self):
        """Fields already surfaced as their own named row key (or as a table
        column) must not also appear in extra_fields — that would render
        them twice."""
        example = {
            'name': 'ex1', 'display_name': 'Ex One', 'version': '1.0',
            'location': 'https://x/y.csv', 'description': 'd', 'data_format': 'CSV',
            'resource_url': 'https://x/r', 'model_years': [2030], 'weather_years': [2012],
            'units': ['MW'], 'scenarios': ['s1'], 'category': 'c', 'provider': 'p',
            'private': True, 'NDA': False,
        }
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        extra = self._rows(meta)[0]['extra_fields']
        self.assertEqual(extra, {})

    def test_extra_fields_omits_empty_values(self):
        """An absent/empty remaining field must not appear at all — the
        template renders nothing extra for a field that isn't in the dict,
        rather than an empty placeholder."""
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv',
                   'sensitivities': [], 'hash_value': ''}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['extra_fields'], {})

    def test_missing_gdd_ancestor_is_treated_as_a_standalone_dataset(self):
        """No GeneralDataDescription ancestor means 'this is a standalone
        dataset's own metadata, walked as a collection-view root' (the
        class-level marker on CatalogDatasetSchema, schema_collections.py)
        — never a malformed shape to skip. An empty ancestors list (an
        actual root call) and a chain that simply never passes through a
        GeneralDataDescription both take this path identically."""
        example = {'name': 'ex1', 'version': '1.0'}
        row = extract_catalog_data_example_row(example, [])
        self.assertIsNotNone(row)
        self.assertEqual(row['direction'], 'dataset')
        self.assertIsNone(row['data_description_name'])

        ancestors = [{'schema_class': ToolSchema, 'field_name': 'inputs', 'value': {}}]
        row2 = extract_catalog_data_example_row(example, ancestors)
        self.assertIsNotNone(row2)
        self.assertEqual(row2['direction'], 'dataset')

    def test_missing_direction_ancestor_leaves_direction_unset(self):
        from pipes.family.contrib.gsc.schemas.catalog_tool import GeneralDataDescription
        example = {'name': 'ex1', 'version': '1.0'}
        ancestors = [{'schema_class': GeneralDataDescription, 'field_name': 'general_data_description',
                      'value': _gdd([example])}]
        row = extract_catalog_data_example_row(example, ancestors)
        self.assertIsNotNone(row)
        self.assertIsNone(row['direction'])
        self.assertEqual(row['category'], 'Load')


class StandaloneDatasetRootTest(TestCase):
    """A standalone catalog_dataset's own metadata, walked exactly the way
    CatalogExamplesView walks it: `walk_collection_view(CatalogDatasetSchema,
    item.live_metadata, VIEW, extract_catalog_data_example_row)`. Proves the
    class-level marker (CatalogDatasetSchema.model_config) and the extractor's
    standalone branch work together end to end, not just in isolation."""

    def _rows(self, meta):
        from pipes.family.contrib.gsc.schemas.catalog_dataset import CatalogDatasetSchema
        return walk_collection_view(CatalogDatasetSchema, meta, VIEW, extract_catalog_data_example_row)

    def test_standalone_dataset_produces_exactly_one_row(self):
        meta = {'name': 'ds1', 'version': '1.0', 'location': 'https://x/y.csv'}
        rows = self._rows(meta)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'ds1')
        self.assertEqual(rows[0]['direction'], 'dataset')

    def test_standalone_dataset_reads_category_provider_private_nda_from_itself(self):
        # CatalogDatasetSchema has no category/provider/private/NDA fields of its
        # own (only ExampleDatasetSchema, its nested-example subclass, adds them),
        # so a standalone dataset's metadata simply won't carry these keys — the
        # extractor's _override reads straight off `example` with no gdd to fall
        # back to, and must not raise when they're absent.
        meta = {'name': 'ds1', 'version': '1.0'}
        row = self._rows(meta)[0]
        self.assertIsNone(row['category'])
        self.assertIsNone(row['provider'])
        self.assertIsNone(row['private'])
        self.assertIsNone(row['NDA'])

    def test_standalone_dataset_other_fields_flow_through_extra_fields(self):
        meta = {
            'name': 'ds1', 'version': '1.0', 'hash_value': 'abc123',
            'temporal_info': {'extent': '2026-2050', 'fidelity': 'annual'},
        }
        row = self._rows(meta)[0]
        self.assertEqual(row['extra_fields']['hash_value'], 'abc123')
        self.assertEqual(row['extra_fields']['temporal_info'], {'extent': '2026-2050', 'fidelity': 'annual'})

    def test_empty_standalone_dataset_metadata_produces_no_error(self):
        self.assertEqual(self._rows({}), [{
            'name': None, 'display_name': None, 'description': None, 'version': None,
            'data_format': None, 'resource_url': None, 'model_years': [], 'weather_years': [],
            'units': [], 'scenarios': [], 'location_type': 'Not specified', 'location_display': '',
            'category': None, 'provider': None, 'private': None, 'NDA': None,
            'data_description_name': None, 'direction': 'dataset', 'extra_fields': {},
        }])


class GetCollectionViewExtractorTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='gsc', defaults={'display_name': 'GSC', 'version': '0.1.0',
                                    'validator': 'pipes.family.contrib.gsc.validators.GscValidator'},
        )
        Family.objects.get_or_create(
            name='default', defaults={'display_name': 'Default', 'version': '0.1.0',
                                       'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def test_gsc_resolves_the_examples_extractor(self):
        self.assertIs(get_collection_view_extractor('gsc', VIEW), extract_catalog_data_example_row)

    def test_default_family_has_no_extractor_for_this_view(self):
        self.assertIsNone(get_collection_view_extractor('default', VIEW))

    def test_unknown_view_name_returns_none(self):
        self.assertIsNone(get_collection_view_extractor('gsc', 'not_a_real_view'))
