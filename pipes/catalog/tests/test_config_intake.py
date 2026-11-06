from django.test import TestCase
from pipes.config.models import ConfigRecord
from pipes.catalog.helpers.config_intake import extract_model_names


class ExtractModelNamesTests(TestCase):
    def _record(self, data, fmt='JSON', name='fallback-name', family='default'):
        return ConfigRecord(name=name, data=data, format=fmt, family=family, is_catalog=True)

    def test_extracts_names_from_catalog_models_key(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029"}, {"name": "solar-2030"}]}')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wind-2029', 'solar-2030'])
        self.assertFalse(result.parse_failed)

    def test_prefers_display_name_over_name(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029", "display_name": "Wind 2029"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['Wind 2029'])

    def test_extracts_dataset_names_from_catalog_datasets_key(self):
        record = self._record('{"catalog_datasets": [{"name": "load-curve"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['load-curve'])

    def test_falls_back_to_ifac_tools_key_for_models(self):
        record = self._record('{"tools": [{"name": "ifac-tool-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['ifac-tool-1'])

    def test_falls_back_to_ifac_datasets_key_for_datasets(self):
        record = self._record('{"datasets": [{"name": "ifac-dataset-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['ifac-dataset-1'])

    def test_unparseable_content_sets_parse_failed_and_falls_back_to_record_name(self):
        record = self._record('{not valid json', name='broken-draft')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['broken-draft'])
        self.assertTrue(result.parse_failed)

    def test_missing_key_is_not_a_parse_failure(self):
        record = self._record('{"something_else": []}', name='no-models-yet')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['no-models-yet'])
        self.assertFalse(result.parse_failed)

    def test_empty_list_is_not_a_parse_failure(self):
        record = self._record('{"catalog_models": []}', name='empty-list')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['empty-list'])
        self.assertFalse(result.parse_failed)

    def test_skips_entries_with_no_name_but_keeps_valid_ones(self):
        record = self._record('{"catalog_models": [{"display_name": ""}, {"name": "valid-one"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['valid-one'])

    def test_falls_back_to_record_name_when_all_entries_nameless(self):
        record = self._record('{"catalog_models": [{"foo": "bar"}]}', name='all-nameless')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['all-nameless'])
        self.assertFalse(result.parse_failed)

    def test_falls_back_to_record_name_when_key_is_not_a_list(self):
        record = self._record('{"catalog_models": "oops-a-string"}', name='wrong-type')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wrong-type'])
        self.assertFalse(result.parse_failed)
