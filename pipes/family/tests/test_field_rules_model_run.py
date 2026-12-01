"""Model run field rules (ADR 0038 §4, model run rows): one test per row and stage.

A model run is In Progress from creation until it is marked Complete; it is never Planning (ADR 0037
§2). `version`, `config` and `env_deps` conflict at every stage (the way forward is a new model run);
`source_code`, `assumptions` and `name` follow the Key type by stage; `description` and `notes` never
give a row and are the only fields that change while the run is Complete.
"""
from datetime import date

from django.test import TestCase
from django.utils import timezone

from pipes.domain.helpers.entity_update import apply_update, plan_update
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, entity_stage
from pipes.domain.models import Entity, EntityVersion
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, complete_editable, complete_editable_labels, evaluate,
)
from pipes.family.contrib.default.policies.field_rules import model_run as model_run_rules
from pipes.family.models import Family

STAGES = (PLANNING, IN_PROGRESS, COMPLETE)
BY_STAGE = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
FIXED = ('version', 'config', 'env_deps')
TODAY = date(2026, 6, 1)


def ensure_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        },
    )


def valid_meta(name='MR', **over):
    meta = {
        'description': 'A model run', 'version': 'v1', 'assumptions': ['a'], 'notes': 'n',
        'source_code': {'location': 'https://example.org/repo.git', 'branch': 'main'},
        'config': {'threads': 4}, 'env_deps': {'python': '3.12'},
    }
    meta.update(over)
    return {'name': name, **meta}


def make_model_run(name='MR', complete=False, **over):
    ensure_family()
    entity = Entity.objects.create(family='default', kind='model_run', name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata=valid_meta(name, **over), is_current=True,
    )
    if complete:
        entity.completed_at = timezone.now()
        entity.save()
        entity = Entity.objects.get(pk=entity.pk)
    return entity


def rows_for(entity, stage, current, proposed):
    return evaluate(entity, stage, current, proposed, Context(entity=entity, today=TODAY))


class ModelRunFixedFieldsTest(TestCase):
    """`version`, `config` and `env_deps` conflict at every stage."""

    VALUES = {
        'version': ('v1', 'v2'),
        'config': ({'threads': 4}, {'threads': 8}),
        'env_deps': ({'python': '3.12'}, {'python': '3.13'}),
    }

    def setUp(self):
        self.model_run = make_model_run()

    def test_conflict_at_every_stage(self):
        for name in FIXED:
            old, new = self.VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.model_run, stage, {name: old}, {name: new})
                    self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                     [(name, 'conflict', self.model_run.pk)])
                    self.assertEqual(rows[0].kind, 'model_run')

    def test_the_row_shows_the_current_value(self):
        rows = rows_for(self.model_run, IN_PROGRESS, {'version': 'v1'}, {'version': 'v2'})
        self.assertEqual(rows[0].current_value, 'v1')
        rows = rows_for(self.model_run, IN_PROGRESS, {'config': {'a': 1}}, {'config': {'a': 2}})
        self.assertEqual(rows[0].current_value, '{"a": 1}')

    def test_the_message_says_the_run_cannot_be_edited_and_names_the_way_forward(self):
        for name in FIXED:
            old, new = self.VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    message = rows_for(self.model_run, stage, {name: old}, {name: new})[0].message
                    self.assertIn(name, message)
                    self.assertIn('cannot be edited', message)
                    self.assertIn('clone the model run', message)
                    self.assertIn('new model run', message)
                    self.assertNotIn('Reopen', message)

    def test_unchanged_gives_no_row(self):
        for name in FIXED:
            old, _ = self.VALUES[name]
            with self.subTest(field=name):
                self.assertEqual(rows_for(self.model_run, COMPLETE, {name: old}, {name: old}), [])

    def test_a_dropped_or_added_key_is_a_change(self):
        self.assertEqual(
            [r.impact for r in rows_for(self.model_run, IN_PROGRESS, {'config': {'a': 1}}, {})],
            ['conflict'],
        )
        self.assertEqual(
            [r.impact for r in rows_for(self.model_run, IN_PROGRESS, {}, {'env_deps': {'a': 1}})],
            ['conflict'],
        )

    def test_the_rules_are_not_allowed_when_complete(self):
        for name in FIXED:
            with self.subTest(field=name):
                self.assertIn(name, model_run_rules.RULES)
                self.assertFalse(getattr(model_run_rules.RULES[name], 'allowed_when_complete', False))


class ModelRunSourceCodeTest(TestCase):
    OLD = {'source_code': {'branch': 'main'}}
    NEW = {'source_code': {'branch': 'release'}}

    def setUp(self):
        self.model_run = make_model_run()

    def test_in_progress_is_a_warning(self):
        rows = rows_for(self.model_run, IN_PROGRESS, self.OLD, self.NEW)
        self.assertEqual([(r.field, r.impact) for r in rows], [('source_code', 'warning')])
        self.assertEqual(rows[0].current_value, '{"branch": "main"}')

    def test_complete_is_a_conflict(self):
        rows = rows_for(self.model_run, COMPLETE, self.OLD, self.NEW)
        self.assertEqual([(r.field, r.impact) for r in rows], [('source_code', 'conflict')])
        self.assertIn('Complete', rows[0].message)

    def test_planning_is_info_by_the_generic_mapping(self):
        rows = rows_for(self.model_run, PLANNING, self.OLD, self.NEW)
        self.assertEqual([(r.field, r.impact) for r in rows], [('source_code', 'info')])

    def test_unchanged_gives_no_row(self):
        self.assertEqual(rows_for(self.model_run, COMPLETE, self.OLD, self.OLD), [])


class ModelRunKeyFieldsTest(TestCase):
    """`assumptions` and `name` are Key fields, graded by the stage."""

    VALUES = {'assumptions': (['a'], ['b']), 'name': ('MR', 'Renamed')}

    def setUp(self):
        self.model_run = make_model_run()

    def test_by_stage(self):
        for name, (old, new) in self.VALUES.items():
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.model_run, stage, {name: old}, {name: new})
                    self.assertEqual([(r.field, r.impact) for r in rows], [(name, BY_STAGE[stage])])
                    self.assertEqual(rows[0].current_value, old if name == 'name' else '["a"]')

    def test_they_are_key_fields_without_a_named_exception(self):
        for name in self.VALUES:
            self.assertIs(model_run_rules.TYPES[name], FieldType.KEY)
            self.assertNotIn(name, model_run_rules.RULES)


class ModelRunNonStructuralFieldsTest(TestCase):
    def test_description_and_notes_give_no_row_at_any_stage(self):
        model_run = make_model_run()
        for name in ('description', 'notes'):
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertEqual(rows_for(model_run, stage, {name: 'a'}, {name: 'b'}), [])
            self.assertIs(model_run_rules.TYPES[name], FieldType.NON_STRUCTURAL)
            self.assertNotIn(name, model_run_rules.RULES)


class ModelRunEndToEndTest(TestCase):
    def test_a_new_model_run_is_in_progress_and_a_version_edit_conflicts(self):
        model_run = make_model_run()
        self.assertEqual(entity_stage(model_run), IN_PROGRESS)
        proposed = valid_meta(version='v2')
        plan = plan_update(model_run, proposed)
        self.assertFalse(plan.can_apply)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('version', 'conflict')])
        result = apply_update(model_run, proposed, confirm_warnings=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(model_run.current_version.metadata, valid_meta())

    def test_config_and_env_deps_edits_conflict_too(self):
        model_run = make_model_run()
        for name, value in (('config', {'threads': 8}), ('env_deps', {'python': '3.13'})):
            with self.subTest(field=name):
                result = apply_update(model_run, valid_meta(**{name: value}), confirm_warnings=True)
                self.assertEqual(result.reason, 'conflict')

    def test_description_and_notes_apply_with_no_warning(self):
        model_run = make_model_run()
        plan = plan_update(model_run, valid_meta(description='New', notes='New notes'))
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(model_run, valid_meta(description='New')).ok)

    def test_a_key_edit_needs_the_confirm_tick(self):
        model_run = make_model_run()
        proposed = valid_meta(assumptions=['b'])
        plan = plan_update(model_run, proposed)
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(apply_update(model_run, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(model_run, proposed, confirm_warnings=True).ok)

    def test_a_complete_model_run_takes_only_description_and_notes(self):
        model_run = make_model_run(complete=True)
        self.assertEqual(entity_stage(model_run), COMPLETE)
        self.assertTrue(apply_update(model_run, valid_meta(description='D', notes='N')).ok)
        for name, value in (('name', 'X'), ('assumptions', ['z']), ('source_code', {'branch': 'x'}),
                            ('version', 'v9'), ('config', {'a': 1}), ('env_deps', {'a': 1})):
            with self.subTest(field=name):
                current = valid_meta(description='D', notes='N')
                proposed = {**current, name: value}
                plan = plan_update(model_run, proposed)
                self.assertFalse(plan.can_apply)
                self.assertEqual(apply_update(model_run, proposed, confirm_warnings=True).reason, 'conflict')


class ModelRunCompleteEditableTest(TestCase):
    def test_only_description_and_notes(self):
        self.assertEqual(complete_editable('model_run'), ['description', 'notes'])
        self.assertEqual(complete_editable_labels('model_run'), ['description', 'notes'])

    def test_exactly_the_non_structural_fields_and_no_marked_exception(self):
        non_structural = {n for n, t in model_run_rules.TYPES.items() if t is FieldType.NON_STRUCTURAL}
        marked = {n for n, r in model_run_rules.RULES.items() if getattr(r, 'allowed_when_complete', False)}
        self.assertEqual(non_structural, {'description', 'notes'})
        self.assertEqual(marked, set())

    def test_every_other_field_conflicts_while_complete(self):
        model_run = Entity(family='default', kind='model_run', name='MR')
        for name in model_run_rules.TYPES:
            if name in complete_editable('model_run'):
                continue
            with self.subTest(field=name):
                rows = evaluate(model_run, COMPLETE, {name: 'a'}, {name: 'b'}, Context(today=TODAY))
                self.assertIn('conflict', [r.impact for r in rows])
