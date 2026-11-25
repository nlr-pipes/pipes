from django.test import TestCase
from pipes.family.contrib.ifac.schemas.catalog_tool import GeneralDataDescription
from pipes.family.contrib.ifac.validators.CatalogToolValidator import CatalogToolValidator


def _valid_tool_payload(extra_input=None):
    """A minimal fully-valid ToolSchema payload — mirrors
    example-data/catalog-models/reeds_single_catalog_model_ifac.toml's
    required-field shape (ToolMaturity's bools, authors, requirements)."""
    payload = {
        'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
        'name': 'test_tool', 'display_name': 'Test Tool', 'type': 'Capacity Expansion',
        'description': ['desc'], 'use_cases': ['planning'], 'prime_organization': 'NLR',
        'authors': [{'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'NLR'}],
        'maturity': {
            'software_license': False, 'publication_history': True,
            'external_validation_documented': True, 'application': True,
            'external_validation_via_usage': True, 'input_output_interoperability': True,
            'data_accessibility_public': True, 'data_accessibility_proprietary': False,
            'secure_for_sensitive_data_handling': True, 'secure_independent_usage': True,
            'usability_via_GUI': False, 'usability_via_CLI': True,
            'accessible_for_external_users': True, 'support_available': True,
            'workflow_integration_list': [],
        },
        'teams': [{'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'}],
        'expected_scenarios': [{'name': 's1', 'description': 'd'}],
        'requirements': {
            'spatial': [{'name': 'Zonal', 'extent': 'CONUS', 'fidelity': 'balancing area'}],
            'temporal': [{'name': 'Annual', 'extent': '2026-2050', 'resolution': 'annual', 'years': [2026]}],
        },
    }
    if extra_input is not None:
        payload['inputs'] = [extra_input]
    return payload


class ExampleDatasetSchemaOverrideFieldsTest(TestCase):
    def test_example_override_fields_survive_validation(self):
        example = {
            'name': 'load_2024', 'version': '1.0', 'location': 'https://example.com/data.csv',
            'category': 'Load (example override)', 'provider': 'Awardee', 'private': True, 'NDA': True,
        }
        gdd = {
            'name': 'Load Forecast Data', 'description': 'desc', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'examples': [example],
        }
        v = CatalogToolValidator(_valid_tool_payload(extra_input={'general_data_description': gdd}))
        self.assertTrue(v.validate(), v.errors)
        ex = v.instance.inputs[0].general_data_description.examples[0]
        self.assertEqual(ex.category, 'Load (example override)')
        self.assertEqual(ex.provider, 'Awardee')
        self.assertTrue(ex.private)
        self.assertTrue(ex.NDA)

    def test_example_without_overrides_defaults_to_none(self):
        example = {'name': 'load_2024', 'version': '1.0', 'location': 'https://example.com/data.csv'}
        gdd = {
            'name': 'Load Forecast Data', 'description': 'desc', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'examples': [example],
        }
        v = CatalogToolValidator(_valid_tool_payload(extra_input={'general_data_description': gdd}))
        self.assertTrue(v.validate(), v.errors)
        ex = v.instance.inputs[0].general_data_description.examples[0]
        self.assertIsNone(ex.category)
        self.assertIsNone(ex.provider)
        self.assertIsNone(ex.private)
        self.assertIsNone(ex.NDA)


class ExamplesCollectionMarkerTest(TestCase):
    def test_examples_field_carries_the_collection_view_marker(self):
        field_info = GeneralDataDescription.model_fields['examples']
        self.assertEqual(field_info.json_schema_extra, {'pipes_collection_view': 'catalog_data_examples'})
