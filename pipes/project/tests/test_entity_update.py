from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from pipes.domain.impact import ImpactPlan
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.models import Family
from pipes.project.helpers import entity_update
from pipes.project.helpers.entity_update import (
    apply_update,
    changed_keys,
    metadata_fingerprint,
    plan_update,
    resolve_validator,
    validate_metadata,
)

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


def stored_metadata(entity):
    return EntityVersion.objects.get(entity=entity).metadata


class ResolveValidatorTest(TestCase):
    def setUp(self):
        ensure_family('default')

    def test_resolve_validator_maps_project_only(self):
        self.assertIs(resolve_validator(make_project()), ProjectValidator)
        model = make_entity(kind='model', meta={'name': 'M'})
        self.assertIsNone(resolve_validator(model))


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
        model = make_entity(kind='model', meta={'name': 'M'})
        self.assertTrue(validate_metadata(model, {'name': ''}))
        # No schema module for ifac/model: nothing to validate against.
        ifac_model = make_entity(family='ifac', kind='model', meta={'name': 'M'})
        self.assertEqual(validate_metadata(ifac_model, {'name': ''}), [])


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
        plan = plan_update(self.project, valid_project_meta(scheduled_end='2026-06-01'))
        self.assertEqual(len(plan.impacts), 1)
        self.assertEqual(plan.impacts[0].kind, 'project_run')
        self.assertEqual(plan.impacts[0].impact, 'warning')
        self.assertTrue(plan.can_apply)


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
