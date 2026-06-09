from django.test import TestCase

from pipes.family.contrib.default.validators import DefaultValidator


class DefaultValidatorViaConfigTest(TestCase):

    def test_valid_project_passes(self):
        data = {
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)

    def test_project_with_project_id_sets_append_mode(self):
        data = {
            'project_id': 'P-001',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in str(e) for e in v.errors))

    def test_invalid_project_section_surfaces_errors(self):
        data = {
            'project': {
                'name': '',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for error in v.errors:
            self.assertIsInstance(error, str)
