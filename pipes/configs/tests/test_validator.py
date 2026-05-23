from django.test import TestCase

from pipes.registry.families.default.validators import DefaultValidator


class ConfigValidatorTypeDiscriminatorTest(TestCase):

    def test_missing_type_key_fails(self):
        v = DefaultValidator({'project': {'name': 'x'}})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in str(e) for e in v.errors))

    def test_invalid_type_value_fails(self):
        v = DefaultValidator({'type': 'unknown'})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in str(e) for e in v.errors))

    def test_project_type_routes_to_project_validator(self):
        data = {
            'type': 'project',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data)
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)

    def test_project_type_with_project_id_sets_flag(self):
        data = {
            'type': 'project',
            'project_id': 'P-001',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data)
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_catalog_type_routes_to_catalog_validator(self):
        data = {
            'type': 'catalog',
        }
        v = DefaultValidator(data)
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertTrue(v.is_catalog)

    def test_project_type_missing_project_section_fails(self):
        data = {'type': 'project'}
        v = DefaultValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in str(e) for e in v.errors))

    def test_invalid_project_section_surfaces_errors(self):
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
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(len(v.errors) > 0)
        # All errors must be strings, not dicts
        for error in v.errors:
            self.assertIsInstance(error, str)
