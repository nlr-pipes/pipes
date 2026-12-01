from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from pipes.domain.impact import ImpactPlan, ImpactRow
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, GroupMembership, GroupResourceBinding, AccessGroup, UserResourceBinding
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.models import Family
from pipes.domain.helpers import entity_update
from pipes.domain.helpers.stage import entity_stage, reopen, set_complete
from pipes.domain.helpers.entity_update import (
    apply_update,
    changed_keys,
    form_fingerprint,
    metadata_fingerprint,
    owning_project,
    owning_projects,
    plan_changes,
    plan_update,
    resolve_validator,
    strip_ui_keys,
    supports_update,
    user_can_update,
    validate_metadata,
    validate_new_metadata,
    NORMALISERS,
    VALIDATOR_MAP,
    POST_APPLY_HOOKS,
)
from pipes.family.contrib.default.validators.DatasetValidator import DatasetValidator
from pipes.family.contrib.default.validators.ModelRunValidator import ModelRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.TaskValidator import TaskValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator

VALIDATORS = {
    'default': 'pipes.family.contrib.default.validators.DefaultValidator',
    'ifac': 'pipes.family.contrib.ifac.validators.IfacValidator',
}


def ensure_family(name):
    Family.objects.get_or_create(
        name=name,
        defaults={'display_name': name.title(), 'validator': VALIDATORS[name]},
    )


def valid_project_meta(**over):
    meta = {
        'name': 'P',
        'title': 'Project P',
        'description': 'A project',
        'owner': {'email': 'o@x.com', 'first_name': 'O', 'last_name': 'Wner'},
        'scheduled_start': '2026-01-01',
        'scheduled_end': '2027-01-01',
        'assumptions': [],
        'requirements': [],
        'scenarios': [],
        'sensitivities': [],
        'milestones': [],
    }
    meta.update(over)
    return meta


def make_entity(family='default', kind='project', meta=None, is_current=True):
    meta = valid_project_meta() if meta is None else meta
    entity = Entity.objects.create(family=family, kind=kind, name=meta.get('name', 'E'))
    EntityVersion.objects.create(entity=entity, version=1, metadata=meta, is_current=is_current)
    return entity


def make_project(family='default', meta=None):
    return make_entity(family=family, kind='project', meta=meta)


def valid_run_meta(**over):
    meta = {
        'name': 'R',
        'description': 'A run',
        'assumptions': [],
        'requirements': {},
        'scenarios': [],
        'scheduled_start': '2026-02-01',
        'scheduled_end': '2026-12-01',
        'topology': [],
    }
    meta.update(over)
    return meta


def make_run(family='default', meta=None):
    return make_entity(
        family=family, kind='project_run', meta=valid_run_meta() if meta is None else meta
    )


def stored_metadata(entity):
    return EntityVersion.objects.get(entity=entity).metadata


class ResolveValidatorTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_resolve_validator_maps_project_and_project_run(self):
        self.assertIs(resolve_validator(make_project()), ProjectValidator)
        self.assertIs(resolve_validator(make_run()), ProjectRunValidator)
        self.assertIs(VALIDATOR_MAP['project_run'], ProjectRunValidator)
        model = make_entity(kind='model', meta={'name': 'M'})
        self.assertIs(resolve_validator(model), ModelValidator)
        self.assertIs(VALIDATOR_MAP['model'], ModelValidator)
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        self.assertIs(resolve_validator(model_run), ModelRunValidator)
        self.assertIs(VALIDATOR_MAP['model_run'], ModelRunValidator)
        dataset = make_entity(kind='dataset', meta={'name': 'D'})
        self.assertIs(resolve_validator(dataset), DatasetValidator)
        self.assertIs(VALIDATOR_MAP['dataset'], DatasetValidator)
        task = make_entity(kind='task', meta={'name': 'T', 'label': 'L'})
        self.assertIs(resolve_validator(task), TaskValidator)
        self.assertIs(VALIDATOR_MAP['task'], TaskValidator)
        unsupported = make_entity(kind='catalog_model', meta={'name': 'C'})
        self.assertIsNone(resolve_validator(unsupported))


class ValidateMetadataTest(TestCase):
    def setUp(self):
        ensure_family('default')
        ensure_family('ifac')

    def test_validate_metadata_valid_returns_empty_list(self):
        project = make_project()
        self.assertEqual(validate_metadata(project, valid_project_meta(name='Q')), [])

    def test_validate_metadata_end_before_start(self):
        project = make_project()
        errors = validate_metadata(
            project, valid_project_meta(scheduled_start='2027-01-01', scheduled_end='2026-01-01')
        )
        self.assertEqual(len(errors), 1)
        self.assertIn('Scheduled start date must be before scheduled end date', errors[0])

    def test_validate_metadata_ifac_project_is_validated(self):
        project = make_project(family='ifac')
        self.assertTrue(validate_metadata(project, {'name': ''}))

    def test_validate_metadata_legacy_kind_uses_schema_only_check(self):
        catalog_model = make_entity(kind='catalog_model', meta={'name': 'C'})
        self.assertTrue(validate_metadata(catalog_model, {'name': ''}))
        # No schema module for ifac/catalog_model: nothing to validate against.
        ifac_catalog_model = make_entity(family='ifac', kind='catalog_model', meta={'name': 'C'})
        self.assertEqual(validate_metadata(ifac_catalog_model, {'name': 'C'}), [])

    def test_validate_metadata_model_run_is_validated_in_every_family(self):
        for family in ('default', 'ifac'):
            model_run = make_entity(family=family, kind='model_run', meta={'name': 'MR', 'version': 'v1'})
            self.assertTrue(validate_metadata(model_run, {'name': 'MR'}), family)
            self.assertTrue(validate_metadata(model_run, {'name': '', 'version': 'v1'}), family)
            self.assertEqual(validate_metadata(model_run, {'name': 'MR', 'version': 'v1'}), [], family)

    def test_validate_metadata_dataset_is_validated_in_every_family(self):
        valid = {
            'name': 'D', 'version': 'v1', 'location': {'p': 'x'}, 'scenarios': ['s'],
            'registration_author': {
                'email': 'a@x.org', 'first_name': 'A', 'last_name': 'B', 'organization': 'O',
            },
            'source_code': {'location': 'l'},
        }
        for family in ('default', 'ifac'):
            dataset = make_entity(family=family, kind='dataset', meta=valid)
            self.assertTrue(validate_metadata(dataset, {'name': 'D'}), family)
            self.assertTrue(validate_metadata(dataset, dict(valid, version=None)), family)
            self.assertTrue(validate_metadata(dataset, dict(valid, location='not a dict')), family)
            self.assertTrue(validate_metadata(dataset, dict(valid, model_years=['abc'])), family)
            self.assertEqual(validate_metadata(dataset, valid), [], family)

    def test_validate_metadata_task_is_validated_in_every_family(self):
        valid = {'name': 'T', 'label': 'QAQC', 'status': 'RUNNING'}
        for family in ('default', 'ifac'):
            task = make_entity(family=family, kind='task', meta=valid)
            self.assertTrue(validate_metadata(task, {'name': 'T'}), family)
            self.assertTrue(validate_metadata(task, dict(valid, status='DONE')), family)
            self.assertTrue(validate_metadata(task, dict(valid, status=None)), family)
            self.assertTrue(validate_metadata(task, dict(valid, input_parameters='x')), family)
            for status in ('PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'):
                self.assertEqual(validate_metadata(task, dict(valid, status=status)), [], family)
            self.assertEqual(validate_metadata(task, {'name': 'T', 'label': 'L'}), [], family)

    def test_validate_metadata_model_is_validated_in_every_family(self):
        for family in ('default', 'ifac'):
            model = make_entity(family=family, kind='model', meta={'name': 'M'})
            self.assertTrue(validate_metadata(model, {'name': ''}), family)


class BlankNameRuleTest(TestCase):
    """A blank (or whitespace-only) ``name`` is refused for every kind, since it is mirrored into Entity.name."""

    BLANK = "Field 'name': must not be blank."
    DATASET = {
        'name': 'D', 'version': 'v1', 'location': {'p': 'x'}, 'scenarios': ['s'],
        'registration_author': {'email': 'a@x.org', 'first_name': 'A', 'last_name': 'B', 'organization': 'O'},
        'source_code': {'location': 'l'},
    }

    def setUp(self):
        ensure_family('default')

    def test_dataset_task_and_model_run_refuse_a_blank_name_once(self):
        cases = {
            'dataset': self.DATASET,
            'task': {'name': 'T', 'label': 'QAQC', 'status': 'PENDING'},
            'model_run': {'name': 'MR', 'version': 'v1'},
            'project_run': valid_run_meta(),
        }
        for kind, valid in cases.items():
            entity = make_entity(kind=kind, meta=valid)
            self.assertEqual(validate_metadata(entity, valid), [], kind)
            for blank in ('', '   ', ' \t'):
                errors = validate_metadata(entity, dict(valid, name=blank))
                blanks = [e for e in errors if e.startswith("Field 'name'")]
                self.assertEqual(len(blanks), 1, (kind, blank, errors))
        entity = make_entity(kind='dataset', meta=self.DATASET)
        self.assertEqual(validate_metadata(entity, dict(self.DATASET, name='  ')), [self.BLANK])

    def test_a_name_with_text_and_a_missing_or_non_string_name_are_not_this_rules_concern(self):
        entity = make_entity(kind='dataset', meta=self.DATASET)
        self.assertEqual(validate_metadata(entity, dict(self.DATASET, name=' padded ')), [])
        self.assertNotIn(self.BLANK, validate_metadata(entity, dict(self.DATASET, name=None)))
        without = {k: v for k, v in self.DATASET.items() if k != 'name'}
        self.assertNotIn(self.BLANK, validate_metadata(entity, without))

    def test_a_team_reports_only_its_own_blank_name_error(self):
        project = make_project()
        team = make_team_in(project, 'Alpha')
        for name in ('', '   '):
            errors = validate_metadata(team, {'name': name, 'members': []})
            self.assertNotIn(self.BLANK, errors)
            self.assertEqual(len([e for e in errors if 'name' in e.lower()]), 1, errors)

    def test_new_metadata_is_checked_too(self):
        project = make_project()
        _, errors = validate_new_metadata('task', project, {'name': '  ', 'label': 'L', 'status': 'PENDING'})
        self.assertEqual(errors, [self.BLANK])
        _, errors = validate_new_metadata('task', project, {'name': 'T', 'label': 'L', 'status': 'PENDING'})
        self.assertEqual(errors, [])
        _, errors = validate_new_metadata('team', project, {'name': ' ', 'members': []})
        self.assertNotIn(self.BLANK, errors)

    def test_apply_update_writes_nothing_for_a_blank_name(self):
        entity = make_entity(kind='dataset', meta=self.DATASET)
        result = apply_update(entity, dict(self.DATASET, name='  '))
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(result.errors, [self.BLANK])
        self.assertEqual(stored_metadata(entity), self.DATASET)


class ValidateRunMetadataTest(TestCase):
    def setUp(self):
        ensure_family('default')
        ensure_family('ifac')
        self.run = make_run()

    def test_valid_run_has_no_errors(self):
        self.assertEqual(validate_metadata(self.run, valid_run_meta(name='Q')), [])

    def test_end_before_start_is_an_error(self):
        errors = validate_metadata(
            self.run, valid_run_meta(scheduled_start='2026-12-01', scheduled_end='2026-02-01')
        )
        self.assertEqual(len(errors), 1)
        self.assertIn('Scheduled start date must be before scheduled end date', errors[0])

    def test_empty_name_is_an_error(self):
        self.assertTrue(validate_metadata(self.run, {'name': ''}))

    def test_ifac_run_is_validated(self):
        run = make_run(family='ifac')
        self.assertTrue(validate_metadata(run, {'name': ''}))

    def test_apply_update_validates_a_run(self):
        bad = valid_run_meta(scheduled_start='2026-12-01', scheduled_end='2026-02-01')
        result = apply_update(self.run, bad)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.run), valid_run_meta())


class NameLengthTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()

    def test_name_over_the_column_width_is_a_validation_error(self):
        errors = validate_metadata(self.project, valid_project_meta(name='x' * 256))
        self.assertEqual(errors, ["Field 'name': must be at most 255 characters."])
        self.assertEqual(validate_metadata(self.project, valid_project_meta(name='x' * 255)), [])

    def test_apply_update_refuses_a_too_long_name_and_writes_nothing(self):
        result = apply_update(self.project, valid_project_meta(name='x' * 256))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.project), valid_project_meta())
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'P')


class PlanUpdateTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()

    def test_plan_update_identical_metadata_has_no_changes(self):
        plan = plan_update(self.project, valid_project_meta())
        self.assertEqual(plan.change_summary, [])
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)

    def test_changed_keys_returns_only_differing_keys(self):
        proposed = valid_project_meta(title='New')
        self.assertEqual(changed_keys(self.project, proposed), {'title': 'New'})

    def test_plan_update_shrinking_end_warns_for_downstream_run(self):
        run = make_entity(
            kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        model = make_entity(kind='model', meta={'name': 'M'})
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        # In Progress (a model run exists below the project): the date rule fires.
        plan = plan_update(self.project, valid_project_meta(scheduled_end='2026-06-01'))
        # The date rule gives the run's row (In Progress: warning) and no row of the project's own.
        self.assertEqual(
            [(r.kind, r.field, r.impact) for r in plan.impacts],
            [('project_run', 'scheduled_end', 'warning')],
        )
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)

    def test_plan_update_ifac_project_uses_the_default_date_policies(self):
        """IFAC has no policies module; it falls back to Default's, so downstream dates are checked."""
        ensure_family('ifac')
        project = make_project(family='ifac')
        run = make_entity(
            family='ifac', kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        model = make_entity(family='ifac', kind='model', meta={'name': 'M'})
        model_run = make_entity(family='ifac', kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        plan = plan_update(project, valid_project_meta(scheduled_end='2026-11-01'))
        self.assertEqual(
            [(r.kind, r.impact) for r in plan.impacts],
            [('project_run', 'warning')],
        )
        self.assertTrue(plan.can_apply)

    def test_plan_update_planning_project_lists_the_run_as_info(self):
        run = make_entity(
            kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        plan = plan_update(self.project, valid_project_meta(scheduled_end='2026-06-01'))
        # The Planning run is listed as `info` (by its own stage); nothing needs a confirm.
        self.assertEqual(
            [(r.kind, r.field, r.impact) for r in plan.impacts],
            [('project_run', 'scheduled_end', 'info')],
        )
        self.assertFalse(plan.needs_confirm)


class ApplyUpdateTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.original = valid_project_meta()

    def test_apply_update_saves_metadata_and_syncs_name(self):
        proposed = valid_project_meta(name='Renamed', title='New title')
        result = apply_update(self.project, proposed)
        self.assertTrue(result.ok)
        self.assertIsNone(result.reason)
        self.assertEqual(stored_metadata(self.project), proposed)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Renamed')

    def test_apply_update_conflict_refuses_and_writes_nothing(self):
        plan = ImpactPlan(entity=self.project, can_apply=False)
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            result = apply_update(self.project, valid_project_meta(title='New'))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'conflict')
        self.assertIs(result.plan, plan)
        self.assertEqual(stored_metadata(self.project), self.original)

    def test_apply_update_invalid_refuses(self):
        result = apply_update(self.project, {'name': ''})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertTrue(result.errors)
        self.assertEqual(stored_metadata(self.project), self.original)

    def test_apply_update_without_current_version(self):
        EntityVersion.objects.filter(entity=self.project).update(is_current=False)
        result = apply_update(self.project, valid_project_meta(title='New'))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'no_version')


def _impact_row(impact):
    return ImpactRow(
        entity_id=1, entity_name='R', kind='project_run', direction='downstream',
        field='scheduled_end', current_value='2026-12-01', impact=impact, message='m',
    )


class ConfirmWarningsTest(TestCase):
    """A plan with a warning needs `confirm_warnings`; info rows and a stage-only change do not."""

    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.original = valid_project_meta()

    def _plan(self, *levels):
        return ImpactPlan(entity=self.project, impacts=[_impact_row(level) for level in levels])

    def _apply(self, plan, **kwargs):
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            return apply_update(self.project, valid_project_meta(title='New'), **kwargs)

    def test_a_warning_without_confirmation_is_refused_and_writes_nothing(self):
        plan = self._plan('warning')
        result = self._apply(plan)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'unconfirmed')
        self.assertIs(result.plan, plan)
        self.assertEqual(stored_metadata(self.project), self.original)
        version = EntityVersion.objects.get(entity=self.project)
        self.assertIsNone(version.updated_by)

    def test_confirm_warnings_false_is_the_default(self):
        result = self._apply(self._plan('info', 'warning'), confirm_warnings=False)
        self.assertEqual(result.reason, 'unconfirmed')

    def test_a_confirmed_warning_applies(self):
        result = self._apply(self._plan('warning'), confirm_warnings=True)
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(self.project)['title'], 'New')

    def test_an_info_only_plan_applies_without_confirmation(self):
        result = self._apply(self._plan('info', 'info'))
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(self.project)['title'], 'New')

    def test_a_conflict_is_refused_even_when_confirmed(self):
        plan = self._plan('warning', 'conflict')
        plan.can_apply = False
        result = self._apply(plan, confirm_warnings=True)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(stored_metadata(self.project), self.original)

    def test_a_conflict_is_reported_before_the_confirmation(self):
        plan = self._plan('warning', 'conflict')
        plan.can_apply = False
        self.assertEqual(self._apply(plan).reason, 'conflict')

    def test_an_unconfirmed_warning_runs_no_post_apply_hook(self):
        hook = mock.Mock()
        with mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            self._apply(self._plan('warning'))
        hook.assert_not_called()

    def test_a_confirmed_warning_runs_the_post_apply_hook_once(self):
        hook = mock.Mock()
        with mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            result = self._apply(self._plan('warning'), confirm_warnings=True)
        self.assertTrue(result.ok)
        hook.assert_called_once()

    def test_invalid_metadata_is_still_reported_as_invalid(self):
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = self._plan('warning')
            result = apply_update(self.project, {'name': ''})
        self.assertEqual(result.reason, 'invalid')

    def test_a_stage_only_change_applies_without_confirmation(self):
        result = apply_update(self.project, valid_project_meta(), complete=True)
        self.assertTrue(result.ok)
        self.assertIsNotNone(Entity.objects.get(pk=self.project.pk).completed_at)

    def test_marking_complete_over_in_progress_descendants_needs_confirmation(self):
        run = make_run()
        model = make_entity(kind='model', meta={'name': 'M'})
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        refused = apply_update(self.project, valid_project_meta(), complete=True)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertTrue(refused.plan.needs_confirm)
        self.assertIsNone(Entity.objects.get(pk=self.project.pk).completed_at)
        accepted = apply_update(
            Entity.objects.get(pk=self.project.pk), valid_project_meta(), complete=True,
            confirm_warnings=True,
        )
        self.assertTrue(accepted.ok)
        self.assertIsNotNone(Entity.objects.get(pk=self.project.pk).completed_at)

    def test_a_team_rename_that_orphans_a_model_needs_confirmation(self):
        team = make_entity(kind='team', meta={'name': 'Alpha', 'description': 'd', 'members': []})
        model = make_entity(kind='model', meta={'name': 'M', 'modeling_team': 'Alpha'})
        EntityRelationship.objects.create(source=team, target=model, label='affiliated')
        proposed = {'name': 'Beta', 'description': 'd', 'members': []}
        refused = apply_update(team, proposed)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertEqual(stored_metadata(team)['name'], 'Alpha')
        self.assertTrue(apply_update(team, proposed, confirm_warnings=True).ok)
        self.assertEqual(stored_metadata(team)['name'], 'Beta')


class ApplyUpdateAuditTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.user = get_user_model().objects.create_user(username='auditor', password='pass')
        self.other = get_user_model().objects.create_user(username='earlier', password='pass')
        self.version = EntityVersion.objects.get(entity=self.project)
        self.version.updated_by = self.other
        self.version.save(update_fields=['updated_by'])
        # Move updated_at into the past so an advance is observable.
        EntityVersion.objects.filter(pk=self.version.pk).update(
            updated_at=self.version.updated_at - timedelta(days=1)
        )
        self.version.refresh_from_db()
        self.before = self.version.updated_at

    def test_apply_with_user_records_updated_by_and_advances_updated_at(self):
        result = apply_update(self.project, valid_project_meta(title='New'), self.user)
        self.assertTrue(result.ok)
        self.version.refresh_from_db()
        self.assertEqual(self.version.updated_by, self.user)
        self.assertGreater(self.version.updated_at, self.before)

    def test_apply_without_user_keeps_updated_by_but_advances_updated_at(self):
        result = apply_update(self.project, valid_project_meta(title='New'))
        self.assertTrue(result.ok)
        self.version.refresh_from_db()
        self.assertEqual(self.version.updated_by, self.other)
        self.assertGreater(self.version.updated_at, self.before)

    def test_anonymous_user_leaves_updated_by_unchanged(self):
        from django.contrib.auth.models import AnonymousUser
        result = apply_update(self.project, valid_project_meta(title='New'), AnonymousUser())
        self.assertTrue(result.ok)
        self.version.refresh_from_db()
        self.assertEqual(self.version.updated_by, self.other)

    def test_invalid_apply_changes_neither(self):
        result = apply_update(self.project, {'name': ''}, self.user)
        self.assertEqual(result.reason, 'invalid')
        self.version.refresh_from_db()
        self.assertEqual(self.version.updated_by, self.other)
        self.assertEqual(self.version.updated_at, self.before)

    def test_conflict_apply_changes_neither(self):
        plan = ImpactPlan(entity=self.project, can_apply=False)
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            result = apply_update(self.project, valid_project_meta(title='New'), self.user)
        self.assertEqual(result.reason, 'conflict')
        self.version.refresh_from_db()
        self.assertEqual(self.version.updated_by, self.other)
        self.assertEqual(self.version.updated_at, self.before)


class FingerprintTest(TestCase):
    def test_fingerprint_ignores_key_order_and_detects_change(self):
        self.assertEqual(
            metadata_fingerprint({'a': 1, 'b': {'x': 1, 'y': 2}}),
            metadata_fingerprint({'b': {'y': 2, 'x': 1}, 'a': 1}),
        )
        self.assertNotEqual(metadata_fingerprint({'a': 1}), metadata_fingerprint({'a': 2}))


def bind(user, entity, level, name=None):
    role, _ = AccessRole.objects.get_or_create(
        name=name or {1: 'Viewer', 2: 'Contributor', 3: 'Editor'}[level], defaults={'level': level}
    )
    UserResourceBinding.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(Entity),
        object_id=entity.pk,
        role=role,
    )


class OwningProjectTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_project_is_its_own_owner(self):
        project = make_project()
        self.assertEqual(owning_project(project), project)

    def test_run_resolves_to_its_project(self):
        project = make_project()
        run = make_run()
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        self.assertEqual(owning_project(run), project)

    def test_run_resolves_through_deeper_ancestors(self):
        project = make_project()
        run = make_run()
        model = make_entity(kind='model', meta={'name': 'M'})
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        self.assertEqual(owning_project(model), project)

    def test_orphan_run_has_no_project(self):
        self.assertIsNone(owning_project(make_run()))


class UserCanUpdateTest(TestCase):
    def setUp(self):
        ensure_family('default')
        User = get_user_model()
        self.user = User.objects.create_user(username='u', password='pass', email='u@x.com')
        self.project = make_project()
        self.run = make_run()
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')

    def test_superuser(self):
        su = get_user_model().objects.create_superuser(username='su', password='pass', email='su@x.com')
        self.assertTrue(user_can_update(su, self.run))

    def test_no_role(self):
        self.assertFalse(user_can_update(self.user, self.run))
        self.assertFalse(user_can_update(self.user, self.project))

    def test_project_level_editor_can_update_a_run(self):
        bind(self.user, self.project, 3)
        self.assertTrue(user_can_update(self.user, self.run))
        self.assertTrue(user_can_update(self.user, self.project))

    def test_project_level_contributor_cannot(self):
        bind(self.user, self.project, 2)
        self.assertFalse(user_can_update(self.user, self.run))

    def test_direct_editor_binding_on_the_run_only(self):
        bind(self.user, self.run, 3)
        self.assertTrue(user_can_update(self.user, self.run))
        self.assertFalse(user_can_update(self.user, self.project))

    def test_group_editor_on_the_project_can_update_a_run(self):
        group = AccessGroup.objects.create(name='g')
        role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        GroupMembership.objects.create(user=self.user, group=group, role=role)
        GroupResourceBinding.objects.create(
            group=group,
            content_type=ContentType.objects.get_for_model(Entity),
            object_id=self.project.pk,
        )
        self.assertTrue(user_can_update(self.user, self.run))

    def test_orphan_run_without_binding(self):
        orphan = make_run()
        bind(self.user, self.project, 3)
        self.assertFalse(user_can_update(self.user, orphan))

    def test_min_level_is_respected(self):
        bind(self.user, self.project, 3)
        self.assertFalse(user_can_update(self.user, self.run, min_level=4))


class MultiProjectAccessTest(TestCase):
    def setUp(self):
        ensure_family('default')
        User = get_user_model()
        self.user = User.objects.create_user(username='mp', password='pass', email='mp@x.com')
        self.older = make_project(meta=valid_project_meta(name='Older'))
        self.newer = make_project(meta=valid_project_meta(name='Newer'))
        self.run = make_run()
        EntityRelationship.objects.create(source=self.older, target=self.run, label='runs')
        EntityRelationship.objects.create(source=self.newer, target=self.run, label='runs')

    def test_owning_projects_lists_every_project_ancestor(self):
        self.assertEqual(set(owning_projects(self.run)), {self.older, self.newer})
        self.assertEqual(owning_projects(self.older), [self.older])
        self.assertEqual(owning_projects(make_run()), [])
        self.assertIn(owning_project(self.run), {self.older, self.newer})

    def test_editor_on_the_older_project_only_is_allowed(self):
        bind(self.user, self.older, 3)
        self.assertTrue(user_can_update(self.user, self.run))

    def test_editor_on_the_newer_project_only_is_allowed(self):
        bind(self.user, self.newer, 3)
        self.assertTrue(user_can_update(self.user, self.run))

    def test_the_highest_role_across_projects_counts(self):
        bind(self.user, self.older, 1)
        bind(self.user, self.newer, 3)
        self.assertTrue(user_can_update(self.user, self.run))
        other = get_user_model().objects.create_user(username='mp2', password='pass', email='mp2@x.com')
        bind(other, self.older, 2)
        bind(other, self.newer, 1)
        self.assertFalse(user_can_update(other, self.run))

    def test_editor_on_an_unrelated_project_is_denied(self):
        unrelated = make_project(meta=valid_project_meta(name='Unrelated'))
        bind(self.user, unrelated, 3)
        self.assertFalse(user_can_update(self.user, self.run))

    def test_deep_descendant_resolves_through_the_project(self):
        model = make_entity(kind='model', meta={'name': 'M'})
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=self.run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        bind(self.user, self.older, 3)
        self.assertTrue(user_can_update(self.user, model_run))

    def test_a_project_is_only_governed_by_its_own_role(self):
        bind(self.user, self.older, 3)
        self.assertTrue(user_can_update(self.user, self.older))
        self.assertFalse(user_can_update(self.user, self.newer))


class UiKeysTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_strip_ui_keys_drops_top_level_underscore_keys_only(self):
        self.assertEqual(
            strip_ui_keys({'a': 1, '_x': 2, 'n': {'_y': 3}}), {'a': 1, 'n': {'_y': 3}}
        )

    def test_strip_ui_keys_non_dict_returns_empty(self):
        self.assertEqual(strip_ui_keys(None), {})
        self.assertEqual(strip_ui_keys([1]), {})

    def test_strip_ui_keys_returns_a_copy(self):
        original = {'a': 1, '_x': 2}
        strip_ui_keys(original)
        self.assertEqual(original, {'a': 1, '_x': 2})

    def test_apply_update_does_not_store_ui_keys(self):
        project = make_project()
        result = apply_update(
            project, valid_project_meta(description='new', _entity_pk=5, _kind_label='x')
        )
        self.assertTrue(result.ok, result.errors)
        stored = stored_metadata(project)
        self.assertEqual(stored['description'], 'new')
        self.assertNotIn('_entity_pk', stored)
        self.assertNotIn('_kind_label', stored)

    def test_a_stored_ui_key_is_removed_on_the_next_apply(self):
        project = make_project(meta=valid_project_meta(_entity_pk=5))
        result = apply_update(project, valid_project_meta(description='new'))
        self.assertTrue(result.ok, result.errors)
        self.assertNotIn('_entity_pk', stored_metadata(project))
        self.assertNotIn('_entity_pk', [c.get('field') for c in result.plan.change_summary])
        self.assertNotIn('_entity_pk', str(result.plan.change_summary))

    def test_plan_update_ignores_underscore_only_difference(self):
        project = make_project()
        plan = plan_update(project, valid_project_meta(_entity_pk=5))
        self.assertEqual(plan.change_summary, [])

    def test_plan_changes_ignores_underscore_keys(self):
        project = make_project()
        plan = plan_changes(project, {'_entity_pk': 5, '_kind_label': 'x'})
        self.assertEqual(plan.change_summary, [])

    def test_supports_update(self):
        self.assertTrue(supports_update(make_project()))
        self.assertTrue(supports_update(make_run()))
        self.assertTrue(supports_update(make_entity(kind='model', meta={'name': 'M'})))
        self.assertTrue(supports_update(make_entity(kind='model_run', meta={'name': 'MR'})))
        self.assertTrue(supports_update(make_entity(kind='dataset', meta={'name': 'D'})))
        self.assertTrue(supports_update(make_entity(kind='task', meta={'name': 'T', 'label': 'L'})))
        self.assertFalse(supports_update(make_entity(kind='catalog_model', meta={'name': 'C'})))


def make_team_in(project, name='Alpha', meta=None):
    team_meta = {'name': name, 'description': 'd', 'members': []} if meta is None else meta
    team = make_entity(kind='team', meta=team_meta)
    EntityRelationship.objects.create(source=project, target=team, label='_contains')
    return team


class TeamUpdateTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.team = make_team_in(self.project)

    def test_team_is_updatable(self):
        self.assertTrue(supports_update(self.team))
        self.assertIs(resolve_validator(self.team), TeamValidator)
        self.assertIs(VALIDATOR_MAP['team'], TeamValidator)

    def test_validate_metadata_returns_schema_errors(self):
        errors = validate_metadata(
            self.team, {'name': 'x', 'members': [{'email': 'bad'}]}
        )
        self.assertTrue(errors)

    def test_validate_metadata_returns_duplicate_name_error(self):
        make_team_in(self.project, 'Beta')
        errors = validate_metadata(self.team, {'name': ' beta ', 'members': []})
        self.assertEqual(errors, ["A team named 'beta' already exists in this project."])

    def test_validate_metadata_allows_unchanged_name(self):
        self.assertEqual(
            validate_metadata(self.team, {'name': 'Alpha', 'description': 'new', 'members': []}),
            [],
        )

    def test_apply_update_stores_trimmed_name_and_syncs_entity_name(self):
        result = apply_update(self.team, {'name': '  Gamma  ', 'description': 'd', 'members': []})
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(stored_metadata(self.team)['name'], 'Gamma')
        self.team.refresh_from_db()
        self.assertEqual(self.team.name, 'Gamma')

    def test_apply_update_refuses_a_duplicate_name(self):
        make_team_in(self.project, 'Beta')
        result = apply_update(self.team, {'name': 'beta', 'members': []})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.team)['name'], 'Alpha')

    def test_plan_update_whitespace_only_name_difference_is_no_change(self):
        plan = plan_update(self.team, {'name': ' Alpha ', 'description': 'd', 'members': []})
        self.assertEqual(plan.change_summary, [])
        self.assertEqual(plan.impacts, [])

    def test_plan_changes_normalises_the_name(self):
        plan = plan_changes(self.team, {'name': ' Alpha '})
        self.assertEqual(plan.change_summary, [])


class ValidateNewMetadataTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        make_team_in(self.project, 'Alpha')

    def test_valid_input_returns_normalised_dict_and_no_errors(self):
        normalised, errors = validate_new_metadata(
            'team', self.project,
            {'name': '  Gamma ', 'description': 'd', 'members': [], '_ui': 1},
        )
        self.assertEqual(errors, [])
        self.assertEqual(normalised, {'name': 'Gamma', 'description': 'd', 'members': []})

    def test_duplicate_name_is_an_error(self):
        _, errors = validate_new_metadata('team', self.project, {'name': 'alpha', 'members': []})
        self.assertEqual(errors, ["A team named 'alpha' already exists in this project."])

    def test_bad_email_is_an_error(self):
        _, errors = validate_new_metadata(
            'team', self.project, {'name': 'Gamma', 'members': [{'email': 'bad'}]}
        )
        self.assertTrue(errors)

    def test_name_over_255_characters_is_an_error(self):
        _, errors = validate_new_metadata(
            'team', self.project, {'name': 'x' * 256, 'members': []}
        )
        self.assertIn("Field 'name': must be at most 255 characters.", errors)

    def test_unsupported_kind_raises_value_error(self):
        with self.assertRaises(ValueError):
            validate_new_metadata('catalog_model', self.project, {'name': 'C'})


class PostApplyHookTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.user = get_user_model().objects.create_user(username='u', password='p')

    def test_hook_receives_entity_old_and_new_metadata_and_user(self):
        hook = mock.Mock()
        original = valid_project_meta()
        proposed = valid_project_meta(title='New title', _entity_pk=9)
        with mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            result = apply_update(self.project, proposed, self.user)
        self.assertTrue(result.ok)
        hook.assert_called_once()
        entity, old, new, user = hook.call_args.args
        self.assertEqual(entity.pk, self.project.pk)
        self.assertEqual(old, original)
        self.assertEqual(new, valid_project_meta(title='New title'))
        self.assertEqual(user, self.user)

    def test_hook_receives_old_and_new_metadata_normalised_alike(self):
        def trim_title(metadata):
            return {**metadata, 'title': metadata['title'].strip()}

        version = EntityVersion.objects.get(entity=self.project, is_current=True)
        version.metadata = valid_project_meta(title='  Old title  ', _kind_label='Project')
        version.save()
        hook = mock.Mock()
        with mock.patch.dict(NORMALISERS, {'project': trim_title}), \
                mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            result = apply_update(self.project, valid_project_meta(title='  New title  '), self.user)
        self.assertTrue(result.ok)
        _, old, new, _ = hook.call_args.args
        self.assertEqual(old, valid_project_meta(title='Old title'))
        self.assertEqual(new, valid_project_meta(title='New title'))

    def test_old_metadata_is_the_value_before_the_write(self):
        seen = {}

        def hook(entity, old, new, user):
            seen['old'] = old
            seen['stored'] = stored_metadata(entity)

        with mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            apply_update(self.project, valid_project_meta(title='New title'), self.user)
        self.assertEqual(seen['old']['title'], 'Project P')
        self.assertEqual(seen['stored']['title'], 'New title')

    def test_hook_runs_after_the_name_is_synced(self):
        names = []
        with mock.patch.dict(
            POST_APPLY_HOOKS, {'project': lambda e, o, n, u: names.append(e.name)}
        ):
            apply_update(self.project, valid_project_meta(name='Renamed'), self.user)
        self.assertEqual(names, ['Renamed'])

    def test_kind_without_a_hook_runs_nothing(self):
        hook = mock.Mock()
        with mock.patch.dict(POST_APPLY_HOOKS, {'project_run': hook}):
            result = apply_update(self.project, valid_project_meta(title='X'), self.user)
        self.assertTrue(result.ok)
        hook.assert_not_called()

    def test_conflict_and_no_version_run_no_hook(self):
        hook = mock.Mock()
        plan = ImpactPlan(entity=self.project, can_apply=False)
        with mock.patch.dict(POST_APPLY_HOOKS, {'project': hook}):
            with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
                analyzer.return_value.analyze.return_value = plan
                self.assertEqual(
                    apply_update(self.project, valid_project_meta(title='X')).reason, 'conflict'
                )
            EntityVersion.objects.filter(entity=self.project).update(is_current=False)
            self.assertEqual(
                apply_update(self.project, valid_project_meta(title='Y')).reason, 'no_version'
            )
        hook.assert_not_called()

    def test_hook_exception_propagates_and_rolls_back_the_apply(self):
        original = valid_project_meta()

        def boom(entity, old, new, user):
            raise RuntimeError('boom')

        with mock.patch.dict(POST_APPLY_HOOKS, {'project': boom}):
            with self.assertRaises(RuntimeError):
                apply_update(self.project, valid_project_meta(name='Renamed'), self.user)
        self.assertEqual(stored_metadata(self.project), original)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'P')


class CompleteLockPlanTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def _complete(self, entity):
        from django.utils import timezone
        entity.completed_at = timezone.now()
        entity.save(update_fields=['completed_at'])
        return entity

    def _model(self, **over):
        meta = {'name': 'M', 'description': 'd', 'scheduled_start': '2026-01-01',
                'scheduled_end': '2026-06-01'}
        meta.update(over)
        return make_entity(kind='model', meta=meta)

    def test_complete_model_changed_date_conflicts_and_blocks_apply(self):
        model = self._complete(self._model())
        plan = plan_update(model, {**model.current_version.metadata, 'scheduled_end': '2026-07-01'})
        conflicts = [r for r in plan.impacts if r.impact == 'conflict']
        self.assertEqual([r.field for r in conflicts], ['scheduled_end'])
        self.assertFalse(plan.can_apply)

    def test_complete_model_changed_description_is_allowed(self):
        model = self._complete(self._model())
        plan = plan_update(model, {**model.current_version.metadata, 'description': 'new'})
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)

    def test_complete_model_unchanged_metadata_is_allowed(self):
        model = self._complete(self._model())
        plan = plan_update(model, dict(model.current_version.metadata))
        self.assertTrue(plan.can_apply)
        self.assertEqual(plan.impacts, [])

    def test_planning_model_changed_date_is_not_locked(self):
        model = self._model()
        plan = plan_update(model, {**model.current_version.metadata, 'scheduled_end': '2026-07-01'})
        self.assertTrue(plan.can_apply)

    def test_lock_row_keeps_policy_warnings_and_marks_unappliable(self):
        # A Complete entity gets no date warnings from the policies (they fire only In Progress),
        # so a warning row from the analyzer is supplied directly to show the lock keeps it.
        project = self._complete(make_project())
        warning = ImpactRow(
            entity_id=1, entity_name='R', kind='project_run', direction='downstream',
            field='scheduled_end', current_value='2026-12-01', impact='warning', message='w',
        )
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = ImpactPlan(project, impacts=[warning])
            plan = plan_update(project, valid_project_meta(scheduled_end='2026-06-01'))
        self.assertEqual({r.impact for r in plan.impacts}, {'warning', 'conflict'})
        self.assertFalse(plan.can_apply)

    def test_complete_entity_gets_no_policy_date_rows(self):
        project = self._complete(make_project())
        run = make_entity(
            kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        plan = plan_update(project, valid_project_meta(scheduled_end='2026-06-01'))
        self.assertEqual({r.impact for r in plan.impacts}, {'conflict'})

    def test_a_policy_conflict_is_not_overwritten_by_the_lock(self):
        project = make_project()
        plan = ImpactPlan(entity=project, can_apply=False)
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            result = plan_update(project, valid_project_meta(title='New'))
        self.assertFalse(result.can_apply)

    def test_apply_update_on_complete_entity_refuses_and_writes_nothing(self):
        model = self._complete(self._model())
        before = stored_metadata(model)
        result = apply_update(model, {**before, 'scheduled_end': '2026-07-01'})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'conflict')
        self.assertFalse(result.plan.can_apply)
        self.assertEqual(stored_metadata(model), before)

    def test_apply_update_conflict_names_the_locked_field_and_how_to_reopen(self):
        model = self._complete(self._model())
        result = apply_update(model, {**stored_metadata(model), 'scheduled_end': '2026-09-01'})
        self.assertEqual(result.reason, 'conflict')
        self.assertFalse(result.plan.can_apply)
        conflicts = [r for r in result.plan.impacts if r.impact == 'conflict']
        self.assertEqual([r.field for r in conflicts], ['scheduled_end'])
        self.assertIn('Reopen it first.', conflicts[0].message)

    def test_apply_update_omitting_a_stored_key_on_a_success_task_writes_nothing(self):
        task = make_entity(
            kind='task',
            meta={'name': 'T', 'status': 'SUCCESS', 'notes': 'n', 'input_datasets': ['A']},
        )
        before = stored_metadata(task)
        omitted = {k: v for k, v in before.items() if k != 'input_datasets'}
        result = apply_update(task, omitted)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(
            [r.field for r in result.plan.impacts if r.impact == 'conflict'], ['input_datasets'],
        )
        self.assertEqual(stored_metadata(task), before)

    def test_apply_update_on_complete_entity_allows_description(self):
        project = self._complete(make_project())
        result = apply_update(project, valid_project_meta(description='Updated'))
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(project)['description'], 'Updated')

    def test_task_success_with_changed_input_datasets_conflicts(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'SUCCESS', 'input_datasets': []})
        plan = plan_update(task, {'name': 'T', 'status': 'SUCCESS', 'input_datasets': ['a']})
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.field for r in plan.impacts if r.impact == 'conflict'], ['input_datasets'])

    def test_task_success_with_only_status_changed_is_allowed(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'SUCCESS', 'input_datasets': []})
        plan = plan_update(task, {'name': 'T', 'status': 'FAILURE', 'input_datasets': []})
        self.assertTrue(plan.can_apply)
        # Leaving SUCCESS is the reopen path: allowed, and a warning the user confirms.
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('status', 'warning')])
        self.assertTrue(plan.needs_confirm)

    def test_task_success_reopens_through_apply_update_with_a_confirmation(self):
        task = make_entity(
            kind='task', meta={'name': 'T', 'label': 'QAQC', 'status': 'SUCCESS', 'input_datasets': []},
        )
        proposed = {'name': 'T', 'label': 'QAQC', 'status': 'PENDING', 'input_datasets': []}
        refused = apply_update(task, proposed)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertEqual(stored_metadata(task)['status'], 'SUCCESS')
        result = apply_update(task, proposed, confirm_warnings=True)
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(task)['status'], 'PENDING')

    def test_complete_project_title_is_editable(self):
        project = self._complete(make_project())
        plan = plan_update(project, valid_project_meta(title='A new title'))
        self.assertTrue(plan.can_apply)
        self.assertEqual(plan.impacts, [])
        result = apply_update(project, valid_project_meta(title='A new title'))
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(project)['title'], 'A new title')

    def test_complete_project_name_and_scheduled_end_conflict(self):
        project = self._complete(make_project())
        plan = plan_update(
            project, valid_project_meta(scenarios=[{'name': 'S', 'description': ''}], scheduled_end='2030-01-01'),
        )
        self.assertFalse(plan.can_apply)
        self.assertEqual(
            {(r.field, r.impact) for r in plan.impacts},
            {('scenarios', 'conflict'), ('scheduled_end', 'conflict')},
        )

    def test_complete_project_name_and_owner_are_editable(self):
        project = self._complete(make_project())
        owner = {'email': 'n@x.com', 'first_name': 'N', 'last_name': 'Ew'}
        plan = plan_update(project, valid_project_meta(name='Renamed', owner=owner))
        self.assertTrue(plan.can_apply)
        self.assertEqual(
            {(r.field, r.impact) for r in plan.impacts}, {('name', 'info'), ('owner', 'info')},
        )

    def test_complete_task_name_is_editable(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'SUCCESS'})
        plan = plan_update(task, {'name': 'T renamed', 'status': 'SUCCESS'})
        self.assertTrue(plan.can_apply)
        self.assertEqual(plan.impacts, [])

    def test_task_success_with_status_and_other_field_is_blocked(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'SUCCESS', 'input_datasets': []})
        plan = plan_update(task, {'name': 'T', 'status': 'PENDING', 'input_datasets': ['a']})
        self.assertFalse(plan.can_apply)

    def _model_with_assumptions(self, complete=True):
        model = self._model(assumptions=['x'])
        return self._complete(model) if complete else model

    def test_complete_model_omitting_a_stored_key_conflicts(self):
        model = self._model_with_assumptions()
        proposed = {k: v for k, v in model.current_version.metadata.items() if k != 'assumptions'}
        plan = plan_update(model, proposed)
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.field for r in plan.impacts if r.impact == 'conflict'], ['assumptions'])

    def test_apply_update_omitting_a_stored_key_on_complete_model_writes_nothing(self):
        model = self._model_with_assumptions()
        before = stored_metadata(model)
        proposed = {k: v for k, v in before.items() if k != 'assumptions'}
        result = apply_update(model, proposed)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(stored_metadata(model), before)

    def test_complete_task_success_omitting_input_datasets_conflicts(self):
        task = make_entity(
            kind='task', meta={'name': 'T', 'status': 'SUCCESS', 'input_datasets': ['a']},
        )
        plan = plan_update(task, {'name': 'T', 'status': 'SUCCESS'})
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.field for r in plan.impacts if r.impact == 'conflict'], ['input_datasets'])

    def test_omitting_an_allowlisted_key_is_allowed(self):
        model = self._complete(self._model())
        proposed = {k: v for k, v in model.current_version.metadata.items() if k != 'description'}
        plan = plan_update(model, proposed)
        self.assertTrue(plan.can_apply)
        self.assertEqual(plan.impacts, [])

    def test_omitting_a_key_on_a_planning_model_is_not_locked(self):
        model = self._model_with_assumptions(complete=False)
        proposed = {k: v for k, v in model.current_version.metadata.items() if k != 'assumptions'}
        plan = plan_update(model, proposed)
        self.assertTrue(plan.can_apply)
        # A Key Non-structural field changed in Planning: listed as info, no confirmation needed.
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('assumptions', 'info')])
        self.assertFalse(plan.needs_confirm)

    def test_ui_keys_in_the_proposal_are_not_a_change(self):
        model = self._complete(self._model())
        plan = plan_update(model, {**model.current_version.metadata, '_kind_label': 'Model'})
        self.assertTrue(plan.can_apply)

    def test_stage_only_submit_on_a_complete_entity_with_all_keys_is_allowed(self):
        model = self._complete(self._model_with_assumptions(complete=False))
        plan = plan_update(model, dict(model.current_version.metadata), complete=False)
        self.assertTrue(plan.can_apply)

    def test_plan_changes_with_a_partial_dict_is_unchanged(self):
        model = self._model_with_assumptions()
        plan = plan_changes(model, {'description': 'x'})
        self.assertTrue(plan.can_apply)

    def test_ui_keys_do_not_trigger_the_lock(self):
        model = self._complete(self._model())
        plan = plan_changes(model, {'_entity_pk': 3, 'description': 'x'})
        self.assertTrue(plan.can_apply)

    def test_a_plan_with_a_mark_derives_the_stage_once(self):
        from pipes.domain.helpers import stage as stage_module

        model = self._model()
        real = stage_module.stages_for
        own = []

        def spy(entities):
            entities = list(entities)
            if len(entities) == 1 and entities[0].pk == model.pk:
                own.append(1)
            return real(entities)

        with mock.patch.object(stage_module, 'stages_for', side_effect=spy):
            plan = plan_update(
                model, {**model.current_version.metadata, 'description': 'x'}, complete=True,
            )
        self.assertEqual(
            [row['field'] for row in plan.change_summary], ['Stage', 'description'],
        )
        self.assertEqual(len(own), 1)

    def test_preview_of_an_unchanged_value_on_a_complete_model_is_not_a_conflict(self):
        model = self._complete(self._model())
        name = model.current_version.metadata['name']
        plan = plan_changes(model, {'name': name})
        self.assertTrue(plan.can_apply)
        self.assertEqual(plan.impacts, [])

    def test_preview_of_a_changed_locked_value_on_a_complete_model_conflicts(self):
        model = self._complete(self._model())
        plan = plan_changes(model, {'requirements': {'cpu': 'changed'}})
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.field for r in plan.impacts if r.impact == 'conflict'], ['requirements'])

    def test_preview_mixing_unchanged_and_allowlisted_values_is_allowed(self):
        model = self._complete(self._model())
        meta = model.current_version.metadata
        plan = plan_changes(model, {'name': meta['name'], 'description': 'changed'})
        self.assertTrue(plan.can_apply)


class FormFingerprintTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_unmarked_entity_matches_the_metadata_fingerprint(self):
        project = make_project()
        self.assertEqual(
            form_fingerprint(project), metadata_fingerprint(valid_project_meta()),
        )

    def test_the_stored_mark_changes_the_fingerprint(self):
        project = make_project()
        before = form_fingerprint(project)
        set_complete(project, None)
        self.assertNotEqual(form_fingerprint(project), before)
        reopen(project)
        self.assertEqual(form_fingerprint(project), before)

    def test_metadata_change_changes_the_fingerprint_of_a_marked_entity(self):
        project = make_project()
        set_complete(project, None)
        marked = form_fingerprint(project)
        EntityVersion.objects.filter(entity=project).update(
            metadata=valid_project_meta(title='Other'),
        )
        project = Entity.objects.get(pk=project.pk)
        self.assertNotEqual(form_fingerprint(project), marked)

    def test_a_task_ignores_a_stray_mark(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'PENDING'})
        before = form_fingerprint(task)
        Entity.objects.filter(pk=task.pk).update(completed_at=timezone.now())
        self.assertEqual(form_fingerprint(Entity.objects.get(pk=task.pk)), before)


class PlanWithStageTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_marking_adds_a_stage_row_to_the_summary(self):
        project = make_project()
        plan = plan_update(project, valid_project_meta(), complete=True)
        self.assertEqual(
            plan.change_summary, [{'field': 'Stage', 'from': 'Planning', 'to': 'Complete'}],
        )
        self.assertTrue(plan.can_apply)

    def test_marking_warns_for_in_progress_descendants(self):
        project = make_project()
        run = make_run()
        model = make_entity(kind='model', meta={'name': 'M'})
        mr = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=mr, label='performs')
        plan = plan_update(project, valid_project_meta(), complete=True)
        warned = {r.entity_id for r in plan.impacts if r.impact == 'warning'}
        self.assertEqual(warned, {run.pk, model.pk, mr.pk})
        self.assertTrue(plan.can_apply)

    def test_stage_row_comes_with_field_changes(self):
        project = make_project()
        plan = plan_update(project, valid_project_meta(title='New'), complete=True)
        self.assertEqual([c['field'] for c in plan.change_summary], ['Stage', 'title'])

    def test_complete_none_leaves_the_plan_untouched(self):
        project = make_project()
        plan = plan_update(project, valid_project_meta())
        self.assertEqual(plan.change_summary, [])

    def test_reopen_has_a_row_and_no_warnings(self):
        project = make_project()
        set_complete(project, None)
        plan = plan_update(project, valid_project_meta(), complete=False)
        self.assertEqual(
            plan.change_summary, [{'field': 'Stage', 'from': 'Complete', 'to': 'Planning'}],
        )
        self.assertEqual(plan.impacts, [])

    def test_reopen_with_a_locked_field_change_conflicts(self):
        project = make_project()
        set_complete(project, None)
        plan = plan_update(project, valid_project_meta(scenarios=[{'name': 'S', 'description': ''}]), complete=False)
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.field for r in plan.impacts if r.impact == 'conflict'], ['scenarios'])

    def test_marking_with_field_change_on_a_planning_entity_is_allowed(self):
        project = make_project()
        plan = plan_update(project, valid_project_meta(title='New'), complete=True)
        self.assertTrue(plan.can_apply)


class ApplyUpdateStageTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.project = make_project()
        self.user = get_user_model().objects.create_user('u', password='p')

    def fresh(self):
        return Entity.objects.get(pk=self.project.pk)

    def test_mark_complete_with_unchanged_metadata(self):
        result = apply_update(self.fresh(), valid_project_meta(), self.user, complete=True)
        self.assertTrue(result.ok)
        project = self.fresh()
        self.assertIsNotNone(project.completed_at)
        self.assertEqual(project.completed_by, self.user)
        self.assertEqual(entity_stage(project), 'complete')

    def test_updated_by_is_recorded_with_the_mark(self):
        apply_update(self.fresh(), valid_project_meta(), self.user, complete=True)
        version = EntityVersion.objects.get(entity=self.project)
        self.assertEqual(version.updated_by, self.user)

    def test_mark_and_field_change_in_one_apply(self):
        result = apply_update(
            self.fresh(), valid_project_meta(title='New'), self.user, complete=True,
        )
        self.assertTrue(result.ok)
        self.assertEqual(stored_metadata(self.project)['title'], 'New')
        self.assertIsNotNone(self.fresh().completed_at)

    def test_reopen_alone(self):
        set_complete(self.project, self.user)
        result = apply_update(self.fresh(), valid_project_meta(), self.user, complete=False)
        self.assertTrue(result.ok)
        project = self.fresh()
        self.assertIsNone(project.completed_at)
        self.assertIsNone(project.completed_by)

    def test_reopen_with_a_field_change_is_refused_and_writes_nothing(self):
        set_complete(self.project, self.user)
        result = apply_update(
            self.fresh(), valid_project_meta(scenarios=[{'name': 'S', 'description': ''}]), self.user, complete=False,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(stored_metadata(self.project), valid_project_meta())
        self.assertIsNotNone(self.fresh().completed_at)

    def test_complete_none_leaves_the_mark_alone(self):
        set_complete(self.project, self.user)
        apply_update(self.fresh(), valid_project_meta(description='d2'), self.user)
        self.assertIsNotNone(self.fresh().completed_at)

    def test_marking_an_already_complete_entity_is_not_an_error(self):
        set_complete(self.project, self.user)
        stamp = self.fresh().completed_at
        result = apply_update(self.fresh(), valid_project_meta(), self.user, complete=True)
        self.assertTrue(result.ok)
        self.assertEqual(self.fresh().completed_at, stamp)

    def test_mark_rolls_back_with_a_failing_hook(self):
        def boom(*args):
            raise RuntimeError('boom')

        with mock.patch.dict(POST_APPLY_HOOKS, {'project': boom}):
            with self.assertRaises(RuntimeError):
                apply_update(
                    self.fresh(), valid_project_meta(title='New'), self.user, complete=True,
                )
        self.assertIsNone(self.fresh().completed_at)
        self.assertEqual(stored_metadata(self.project), valid_project_meta())

    def test_a_failing_mark_rolls_back_the_metadata(self):
        def mark_then_fail(entity, user=None):
            set_complete(entity, user)
            raise RuntimeError('boom')

        with mock.patch.object(entity_update, 'set_complete', side_effect=mark_then_fail):
            with self.assertRaises(RuntimeError):
                apply_update(
                    self.fresh(), valid_project_meta(title='New'), self.user, complete=True,
                )
        self.assertEqual(stored_metadata(self.project), valid_project_meta())
        project = self.fresh()
        self.assertIsNone(project.completed_at)
        self.assertIsNone(project.completed_by)
        self.assertEqual(
            EntityVersion.objects.get(entity=self.project).updated_by, None,
        )

    def test_a_failing_reopen_rolls_back_the_metadata_and_keeps_the_mark(self):
        set_complete(self.project, self.user)
        stamp = self.fresh().completed_at
        def reopen_then_fail(entity):
            reopen(entity)
            raise RuntimeError('boom')

        with mock.patch.object(entity_update, 'reopen', side_effect=reopen_then_fail):
            with self.assertRaises(RuntimeError):
                apply_update(
                    self.fresh(), valid_project_meta(description='changed'), self.user,
                    complete=False,
                )
        self.assertEqual(self.fresh().completed_at, stamp)
        self.assertEqual(stored_metadata(self.project), valid_project_meta())

    def test_invalid_metadata_does_not_mark(self):
        result = apply_update(self.fresh(), {'name': ''}, self.user, complete=True)
        self.assertEqual(result.reason, 'invalid')
        self.assertIsNone(self.fresh().completed_at)

    def test_a_kind_without_a_stored_mark_raises_before_writing(self):
        task = make_entity(kind='task', meta={'name': 'T', 'status': 'PENDING'})
        with self.assertRaises(ValueError):
            apply_update(task, {'name': 'T', 'status': 'RUNNING'}, self.user, complete=True)
        self.assertEqual(stored_metadata(task)['status'], 'PENDING')
