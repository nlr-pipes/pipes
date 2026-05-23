from django.test import TestCase

from pipes.registry.families.default.validators import DefaultValidator


VALID_PROJECT_DATA = {
    'type': 'project',
    'project': {
        'name': 'testproj',
        'title': 'Test Project',
        'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
        'scheduled_start': '2024-01-01',
        'scheduled_end': '2024-12-31',
    }
}


class DefaultValidatorTest(TestCase):

    def test_valid_project_config_passes(self):
        v = DefaultValidator(VALID_PROJECT_DATA)
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)
        self.assertEqual(v.project.name, 'testproj')
        self.assertFalse(v.is_catalog)

    def test_missing_type_key_fails(self):
        v = DefaultValidator({'project': {'name': 'x'}})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in e for e in v.errors))
        for e in v.errors:
            self.assertIsInstance(e, str)

    def test_invalid_type_value_fails(self):
        v = DefaultValidator({'type': 'unknown'})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in e for e in v.errors))

    def test_missing_project_section_fails(self):
        v = DefaultValidator({'type': 'project'})
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_date_range_validation_start_after_end_fails(self):
        data = {
            'type': 'project',
            'project': {
                'name': 'proj',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-12-31',
                'scheduled_end': '2024-01-01',
            }
        }
        v = DefaultValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_catalog_type_passes_and_sets_flag(self):
        v = DefaultValidator({'type': 'catalog'})
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertTrue(v.is_catalog)

    def test_project_id_sets_append_mode(self):
        data = dict(VALID_PROJECT_DATA)
        data['project_id'] = 'P-001'
        v = DefaultValidator(data)
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_invalid_project_section_errors_are_strings(self):
        data = {
            'type': 'project',
            'project': {
                'name': '',  # invalid — empty name
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data)
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for e in v.errors:
            self.assertIsInstance(e, str)
