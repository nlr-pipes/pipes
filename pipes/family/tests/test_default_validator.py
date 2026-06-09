from django.test import TestCase

from pipes.family.contrib.default.validators import DefaultValidator


VALID_PROJECT_DATA = {
    'project': {
        'name': 'testproj',
        'title': 'Test Project',
        'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
        'scheduled_start': '2024-01-01',
        'scheduled_end': '2024-12-31',
    }
}


class DefaultValidatorProjectTest(TestCase):

    def test_valid_project_passes(self):
        v = DefaultValidator(VALID_PROJECT_DATA, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)
        self.assertEqual(v.project.name, 'testproj')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_date_range_start_after_end_fails(self):
        data = {
            'project': {
                'name': 'proj',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-12-31',
                'scheduled_end': '2024-01-01',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_project_id_sets_append_mode(self):
        data = dict(VALID_PROJECT_DATA)
        data['project_id'] = 'P-001'
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_invalid_project_section_errors_are_strings(self):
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
        for e in v.errors:
            self.assertIsInstance(e, str)


class DefaultValidatorUnknownKindTest(TestCase):

    def test_unknown_kind_fails(self):
        v = DefaultValidator({}, kind='unknown_kind')
        self.assertFalse(v.validate())
        self.assertTrue(any('kind' in e for e in v.errors))
