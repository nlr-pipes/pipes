from django.test import TestCase

from pipes.family.contrib.default.validators import DefaultValidator
from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.schemas.project import ProjectSchemaV1


class DefaultValidatorProjectTest(TestCase):

    def test_valid_project_passes(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.validated_data['project'])
        self.assertEqual(v.validated_data['project'].name, 'testproj')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_date_range_start_after_end_fails(self):
        data = {
            'project': {
                'name': 'proj',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
                'scheduled_start': '2024-12-31',
                'scheduled_end': '2024-01-01',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_project_id_sets_operation_mode_update(self):
        data = {**VALID_FULL_CONFIG, 'project_id': 'P-001'}
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertEqual(v.operation_mode, 'update')

    def test_invalid_project_section_errors_are_strings(self):
        data = {
            'project': {
                'name': '',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for e in v.errors:
            self.assertIsInstance(e, str)


VALID_TEAM = {
    'name': 'reeds_team',
    'description': 'ReEDS modeling team',
    'members': [
        {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@nlr.gov'},
    ],
}


class TeamValidatorTest(TestCase):

    def test_valid_team_passes(self):
        v = TeamValidator(VALID_TEAM)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'reeds_team')

    def test_team_no_members_passes(self):
        v = TeamValidator({'name': 'empty_team'})
        self.assertTrue(v.validate())

    def test_missing_name_fails(self):
        v = TeamValidator({'members': []})
        self.assertFalse(v.validate())

    def test_member_invalid_email_fails(self):
        data = {
            'name': 'team1',
            'members': [{'first_name': 'Bob', 'email': 'not-an-email'}],
        }
        v = TeamValidator(data)
        self.assertFalse(v.validate())


VALID_MODEL = {
    'name': 'reeds',
    'type': 'Capacity Expansion',
    'description': 'ReEDS model',
    'modeling_team': 'reeds_team',
    'scheduled_start': '2024-02-01',
    'scheduled_end': '2024-05-31',
}


class ModelValidatorTest(TestCase):

    def test_valid_model_passes(self):
        v = ModelValidator(VALID_MODEL)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'reeds')

    def test_start_after_end_fails(self):
        data = {**VALID_MODEL, 'scheduled_start': '2024-08-01', 'scheduled_end': '2024-03-01'}
        v = ModelValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_missing_name_fails(self):
        data = {**VALID_MODEL}
        del data['name']
        v = ModelValidator(data)
        self.assertFalse(v.validate())

    def test_missing_modeling_team_fails(self):
        data = {**VALID_MODEL}
        del data['modeling_team']
        v = ModelValidator(data)
        self.assertFalse(v.validate())

    def test_missing_type_fails(self):
        data = {**VALID_MODEL}
        del data['type']
        v = ModelValidator(data)
        self.assertFalse(v.validate())


VALID_FULL_CONFIG = {
    'project': {
        'name': 'testproj',
        'title': 'Test Project',
        'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
        'scheduled_start': '2024-01-01',
        'scheduled_end': '2024-12-31',
    },
    'project_runs': [
        {
            'name': 'run_1',
            'scheduled_start': '2024-02-01',
            'scheduled_end': '2024-06-30',
            'models': [
                {
                    'name': 'reeds',
                    'type': 'Capacity Expansion',
                    'description': 'ReEDS model',
                    'modeling_team': 'reeds_team',
                    'scheduled_start': '2024-02-01',
                    'scheduled_end': '2024-05-31',
                },
            ],
        },
    ],
    'teams': [
        {
            'name': 'reeds_team',
            'members': [{'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@nlr.gov'}],
        },
    ],
}


class DefaultValidatorFullConfigTest(TestCase):

    def test_valid_full_config_passes(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        self.assertTrue(v.validate(), v.errors)
        self.assertIsNotNone(v.validated_data['project'])
        self.assertEqual(len(v.validated_data['project_runs']), 1)
        self.assertEqual(len(v.validated_data['models']), 1)
        self.assertEqual(len(v.validated_data['teams']), 1)

    def test_operation_mode_create_by_default(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        self.assertEqual(v.operation_mode, 'create')

    def test_operation_mode_update_when_project_id_present(self):
        data = {**VALID_FULL_CONFIG, 'project_id': 'P-001'}
        v = DefaultValidator(data, kind='project')
        self.assertEqual(v.operation_mode, 'update')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_invalid_project_stops_before_runs(self):
        data = {
            **VALID_FULL_CONFIG,
            'project': {
                'name': '',
                'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertIsNone(v.validated_data['project'])
        self.assertEqual(v.validated_data['project_runs'], [])

    def test_invalid_first_run_stops_before_second_run(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_bad',
                    'scheduled_start': '2024-09-01',
                    'scheduled_end': '2024-02-01',
                    'models': [],
                },
                {
                    'name': 'run_good',
                    'scheduled_start': '2024-07-01',
                    'scheduled_end': '2024-09-30',
                    'models': [],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertEqual(v.validated_data['project_runs'], [])

    def test_run_dates_outside_project_fails(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_1',
                    'scheduled_start': '2023-01-01',
                    'scheduled_end': '2024-06-30',
                    'models': [],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('run_1' in e for e in v.errors))

    def test_model_dates_outside_run_fails(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_1',
                    'scheduled_start': '2024-02-01',
                    'scheduled_end': '2024-06-30',
                    'models': [
                        {
                            'name': 'reeds',
                            'type': 'Capacity Expansion',
                            'description': 'ReEDS',
                            'modeling_team': 'reeds_team',
                            'scheduled_start': '2024-02-01',
                            'scheduled_end': '2024-09-30',
                        },
                    ],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('reeds' in e for e in v.errors))

    def test_unknown_kind_fails(self):
        v = DefaultValidator({}, kind='unknown_kind')
        self.assertFalse(v.validate())
        self.assertTrue(any('kind' in e for e in v.errors))

    def test_config_with_no_runs_or_teams_passes(self):
        data = {'project': VALID_FULL_CONFIG['project']}
        v = DefaultValidator(data, kind='project')
        self.assertTrue(v.validate(), v.errors)
        self.assertEqual(v.validated_data['project_runs'], [])
        self.assertEqual(v.validated_data['teams'], [])


VALID_PROJECT = {
    'name': 'testproj',
    'title': 'Test Project',
    'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
    'scheduled_start': '2024-01-01',
    'scheduled_end': '2024-12-31',
}


class ProjectValidatorTest(TestCase):

    def test_valid_project_passes(self):
        v = ProjectValidator(VALID_PROJECT)
        self.assertTrue(v.validate())
        self.assertIsNotNone(v.instance)
        self.assertEqual(v.instance.name, 'testproj')

    def test_missing_owner_fails(self):
        data = {**VALID_PROJECT}
        del data['owner']
        v = ProjectValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('owner' in e for e in v.errors))

    def test_dates_ordered_passes(self):
        v = ProjectValidator(VALID_PROJECT)
        self.assertTrue(v.validate())

    def test_start_after_end_fails(self):
        data = {**VALID_PROJECT, 'scheduled_start': '2024-12-31', 'scheduled_end': '2024-01-01'}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_start_equal_end_fails(self):
        data = {**VALID_PROJECT, 'scheduled_start': '2024-06-01', 'scheduled_end': '2024-06-01'}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())

    def test_empty_name_fails(self):
        data = {**VALID_PROJECT, 'name': ''}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())


VALID_RUN = {
    'name': 'run_1',
    'description': 'First run',
    'scheduled_start': '2024-02-01',
    'scheduled_end': '2024-06-30',
}

VALID_PROJECT_INSTANCE = ProjectSchemaV1(
    name='testproj',
    owner={'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
    scheduled_start='2024-01-01',
    scheduled_end='2024-12-31',
)


class ProjectRunValidatorTest(TestCase):

    def test_valid_run_passes(self):
        v = ProjectRunValidator(VALID_RUN)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'run_1')

    def test_start_after_end_fails(self):
        data = {**VALID_RUN, 'scheduled_start': '2024-09-01', 'scheduled_end': '2024-02-01'}
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_missing_name_fails(self):
        data = {**VALID_RUN}
        del data['name']
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())

    def test_missing_scheduled_start_fails(self):
        data = {**VALID_RUN}
        del data['scheduled_start']
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())


class DefaultValidatorProjectRunKindTest(TestCase):

    def _project_meta(self):
        return {
            'name': 'test_project',
            'title': 'Test Project',
            'scheduled_start': '2025-01-01',
            'scheduled_end': '2025-12-31',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
        }

    def _run_data(self):
        return {
            'project_runs': [
                {
                    'name': 'run1',
                    'description': 'Test run',
                    'scheduled_start': '2025-03-01',
                    'scheduled_end': '2025-06-30',
                }
            ]
        }

    def test_project_run_kind_validates_without_project_section(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='project_run', context={'project': self._project_meta()})
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertEqual(len(v.validated_data['project_runs']), 1)

    def test_project_run_kind_rejects_run_outside_project_dates(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {
            'project_runs': [
                {
                    'name': 'run_late',
                    'description': 'Run outside project window',
                    'scheduled_start': '2026-01-01',
                    'scheduled_end': '2026-06-30',
                }
            ]
        }
        v = DefaultValidator(data, kind='project_run', context={'project': self._project_meta()})
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('date range' in e for e in v.errors))

    def test_project_run_kind_fails_without_context(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='project_run')
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('context' in e.lower() or 'project' in e.lower() for e in v.errors))

    def test_unsupported_kind_still_rejected(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        v = DefaultValidator({}, kind='model')
        result = v.validate()
        self.assertFalse(result)


class DefaultValidatorModelRunKindTest(TestCase):

    def _model_meta(self):
        return {
            'name': 'dsgrid',
            'type': 'Energy Demand',
            'description': 'Demand model',
            'modeling_team': 'demand_team',
            'scheduled_start': '2025-03-01',
            'scheduled_end': '2025-04-30',
        }

    def _run_data(self):
        return {
            'model_runs': [
                {
                    'name': 'dsgrid_baseline_2025',
                    'description': 'Baseline run',
                    'version': '3.0.0',
                }
            ]
        }

    def test_model_run_kind_validates_without_project_section(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertEqual(len(v.validated_data['model_runs']), 1)
        self.assertEqual(v.validated_data['model_runs'][0].name, 'dsgrid_baseline_2025')

    def test_model_run_kind_fails_without_context(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='model_run')
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('context' in e.lower() or 'model' in e.lower() for e in v.errors))

    def test_model_run_kind_fails_missing_name(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {'model_runs': [{'description': 'no name', 'version': '1.0'}]}
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertFalse(result)

    def test_model_run_kind_fails_missing_version(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {'model_runs': [{'name': 'run1', 'description': 'no version'}]}
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertFalse(result)
