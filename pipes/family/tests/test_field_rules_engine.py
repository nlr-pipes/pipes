"""The field-rules engine (ADR 0038 §3): outcome by field type and stage, per-field exceptions, the
changed-field comparison and the Context."""
from datetime import date
from importlib import import_module
from unittest import mock

from django.test import SimpleTestCase, TestCase

from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING
from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies import field_rules
from pipes.family.contrib.default.policies.field_rules import task as task_rules
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, changed_fields, evaluate, field_type,
)

STAGES = (PLANNING, IN_PROGRESS, COMPLETE)
SEVERITY = {
    FieldType.KEY: {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'},
    FieldType.STRUCTURAL: {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'},
}
# One field of each type per kind, none of them carrying a named exception.
SAMPLE = {
    'project': {FieldType.KEY: 'assumptions', FieldType.STRUCTURAL: 'scenarios',
                FieldType.NON_STRUCTURAL: 'description'},
    'project_run': {FieldType.KEY: 'assumptions', FieldType.STRUCTURAL: 'scenarios',
                    FieldType.NON_STRUCTURAL: 'description'},
    'model': {FieldType.KEY: 'assumptions', FieldType.STRUCTURAL: 'expected_scenarios',
              FieldType.NON_STRUCTURAL: 'description'},
    'model_run': {FieldType.KEY: 'assumptions', FieldType.NON_STRUCTURAL: 'notes'},
    'dataset': {FieldType.KEY: 'units', FieldType.STRUCTURAL: 'hash_value',
                FieldType.NON_STRUCTURAL: 'description'},
    'task': {FieldType.KEY: 'steps', FieldType.STRUCTURAL: 'input_datasets',
             FieldType.NON_STRUCTURAL: 'notes'},
}


def make(kind, name='E', metadata=None):
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata=metadata or {'name': name}, is_current=True,
    )
    return entity


def ctx(entity=None):
    return Context(entity=entity, today=date(2026, 6, 1))


class ChangedFieldsTest(SimpleTestCase):
    def test_a_changed_value(self):
        self.assertEqual(changed_fields({'a': 1, 'b': 2}, {'a': 1, 'b': 3}), {'b'})

    def test_an_added_key(self):
        self.assertEqual(changed_fields({'a': 1}, {'a': 1, 'b': 2}), {'b'})

    def test_an_omitted_key_counts_as_changed(self):
        self.assertEqual(changed_fields({'a': 1, 'b': 2}, {'a': 1}), {'b'})

    def test_unchanged_is_empty(self):
        self.assertEqual(changed_fields({'a': [1]}, {'a': [1]}), set())

    def test_underscore_keys_are_stripped_on_both_sides(self):
        self.assertEqual(
            changed_fields({'a': 1, '_old': 1}, {'a': 1, '_entity_pk': 5, '_kind_label': 'x'}),
            set(),
        )

    def test_a_key_set_to_none_equals_an_omitted_key_only_when_stored_none(self):
        self.assertEqual(changed_fields({'a': None}, {}), set())
        self.assertEqual(changed_fields({'a': 1}, {'a': None}), {'a'})


class ContextTest(TestCase):
    def test_holds_the_clock(self):
        self.assertEqual(Context(entity=None, today=date(2026, 1, 2)).today, date(2026, 1, 2))

    def test_descendants_and_stages_are_loaded_once_and_lazily(self):
        project = make('project', 'P')
        run = make('project_run', 'R')
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        context = Context(entity=project, today=date(2026, 1, 1))
        with mock.patch.object(field_rules, 'stages_for', wraps=field_rules.stages_for) as spy:
            self.assertEqual([e.pk for e in context.descendants], [run.pk])
            self.assertEqual(context.descendant_stages, {run.pk: PLANNING})
            context.descendant_stages
            context.descendants
        self.assertEqual(spy.call_count, 1)

    def test_nothing_is_loaded_until_asked(self):
        project = make('project', 'P')
        with mock.patch.object(field_rules, 'stages_for') as spy:
            Context(entity=project, today=date(2026, 1, 1))
        spy.assert_not_called()


class TypeByStageTest(TestCase):
    def test_every_type_and_stage(self):
        for kind, fields in SAMPLE.items():
            entity = make(kind, 'E')
            for ftype, name in fields.items():
                for stage in STAGES:
                    with self.subTest(kind=kind, field=name, type=ftype.value, stage=stage):
                        self.assertEqual(field_type(kind, name), ftype)
                        rows = evaluate(entity, stage, {name: 'old'}, {name: 'new'}, ctx(entity))
                        if ftype is FieldType.NON_STRUCTURAL:
                            self.assertEqual(rows, [])
                            continue
                        self.assertEqual(len(rows), 1)
                        self.assertEqual(rows[0].impact, SEVERITY[ftype][stage])

    def test_row_shape(self):
        entity = make('project', 'P')
        rows = evaluate(entity, IN_PROGRESS, {'assumptions': 'old'}, {'assumptions': 'new'}, ctx(entity))
        row = rows[0]
        self.assertIsInstance(row, ImpactRow)
        self.assertEqual(
            (row.entity_id, row.entity_name, row.kind, row.direction, row.field, row.current_value),
            (entity.pk, 'P', 'project', 'upstream', 'assumptions', 'old'),
        )

    def test_message_names_the_field_its_type_and_the_stage(self):
        entity = make('project', 'P')
        expect = {
            (FieldType.KEY, PLANNING): ('assumptions', 'Key Non-structural', 'Planning'),
            (FieldType.KEY, IN_PROGRESS): ('assumptions', 'Key Non-structural', 'In Progress'),
            (FieldType.KEY, COMPLETE): ('assumptions', 'Key Non-structural', 'Complete'),
            (FieldType.STRUCTURAL, PLANNING): ('scenarios', 'Structural', 'Planning'),
            (FieldType.STRUCTURAL, IN_PROGRESS): ('scenarios', 'Structural', 'In Progress'),
            (FieldType.STRUCTURAL, COMPLETE): ('scenarios', 'Structural', 'Complete'),
        }
        for (ftype, stage), (name, type_label, stage_label) in expect.items():
            rows = evaluate(entity, stage, {name: 'a'}, {name: 'b'}, ctx(entity))
            for part in (name, type_label, stage_label):
                self.assertIn(part, rows[0].message, (ftype, stage, part))

    def test_complete_message_says_how_to_reopen(self):
        entity = make('model', 'M')
        rows = evaluate(entity, COMPLETE, {'scheduled_end': 'a'}, {'scheduled_end': 'b'}, ctx(entity))
        self.assertIn('Reopen it first.', rows[0].message)
        self.assertIn('while the Model is Complete', rows[0].message)

    def test_complete_message_uses_the_kind_label_of_a_multiword_kind(self):
        entity = make('project_run', 'R')
        rows = evaluate(entity, COMPLETE, {'assumptions': ['a']}, {'assumptions': ['b']}, ctx(entity))
        self.assertIn('while the Project Run is Complete', rows[0].message)

    def test_a_list_value_is_shown_as_compact_text(self):
        entity = make('project', 'P')
        rows = evaluate(entity, PLANNING, {'assumptions': [{'name': 'a'}]}, {'assumptions': []}, ctx(entity))
        self.assertEqual(rows[0].current_value, '[{"name": "a"}]')

    def test_a_long_value_is_cut(self):
        entity = make('project', 'P')
        rows = evaluate(entity, PLANNING, {'assumptions': ['x' * 500]}, {'assumptions': []}, ctx(entity))
        self.assertLessEqual(len(rows[0].current_value), 83)
        self.assertTrue(rows[0].current_value.endswith('...'))

    def test_an_unlisted_field_counts_as_structural(self):
        entity = make('project', 'P')
        rows = evaluate(entity, COMPLETE, {'brand_new': 1}, {'brand_new': 2}, ctx(entity))
        self.assertEqual([(r.field, r.impact) for r in rows], [('brand_new', 'conflict')])


class QueryCountTest(TestCase):
    def count(self, entity, fields):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        # `expected_scenarios` takes a real list so the rule lists the datasets under the model.
        current = {name: ['old'] if name == 'expected_scenarios' else 'old' for name in fields}
        proposed = {name: [] if name == 'expected_scenarios' else 'new' for name in fields}
        with CaptureQueriesContext(connection) as queries:
            rows = evaluate(entity, IN_PROGRESS, current, proposed, ctx(entity))
        self.assertEqual(len(rows), len(fields))
        return len(queries)

    def test_the_number_of_queries_does_not_grow_with_the_changed_fields(self):
        entity = make('model', 'M')
        run = make('model_run', 'MR')
        EntityRelationship.objects.create(source=entity, target=run, label='performs')
        EntityRelationship.objects.create(
            source=run, target=make('dataset', 'D', {'name': 'D', 'scenarios': ['old']}), label='produced')
        one = self.count(entity, ['assumptions', 'expected_scenarios'])
        many = self.count(entity, ['assumptions', 'modeling_team', 'requirements', 'expected_scenarios'])
        self.assertEqual(one, many)

    def test_the_date_fields_add_no_per_field_queries(self):
        entity = make('model', 'M')
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def count(current, proposed):
            with CaptureQueriesContext(connection) as queries:
                evaluate(entity, IN_PROGRESS, current, proposed, ctx(entity))
            return len(queries)

        end = ({'scheduled_end': '2027-01-01'}, {'scheduled_end': '2026-01-01'})
        both = ({'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
                {'scheduled_start': '2026-06-01', 'scheduled_end': '2026-09-01'})
        self.assertEqual(count(*end), count(*both))

    def test_no_row_means_no_query(self):
        entity = make('model', 'M')
        with self.assertNumQueries(0):
            evaluate(entity, COMPLETE, {'description': 'a'}, {'description': 'b'}, ctx(entity))


class ChangedOnlyTest(TestCase):
    def test_an_unchanged_field_gives_no_row(self):
        entity = make('project', 'P')
        for stage in STAGES:
            self.assertEqual(
                evaluate(entity, stage, {'assumptions': ['a']}, {'assumptions': ['a']}, ctx(entity)), [],
            )

    def test_an_omitted_key_counts_as_changed(self):
        entity = make('project', 'P')
        rows = evaluate(entity, COMPLETE, {'assumptions': ['a'], 'name': 'P'}, {'name': 'P'}, ctx(entity))
        self.assertEqual([r.field for r in rows], ['assumptions'])

    def test_omitting_a_non_structural_key_gives_no_row(self):
        entity = make('project', 'P')
        self.assertEqual(
            evaluate(entity, COMPLETE, {'description': 'd'}, {}, ctx(entity)), [],
        )

    def test_underscore_keys_are_ignored(self):
        entity = make('project', 'P')
        rows = evaluate(
            entity, COMPLETE, {'name': 'P'}, {'name': 'P', '_entity_pk': 3, '_kind_label': 'Project'},
            ctx(entity),
        )
        self.assertEqual(rows, [])

    def test_one_row_per_changed_field_in_a_stable_order(self):
        entity = make('model', 'M')
        rows = evaluate(
            entity, COMPLETE,
            {'scheduled_start': 'a', 'scheduled_end': 'a', 'description': 'a'},
            {'scheduled_start': 'b', 'scheduled_end': 'b', 'description': 'b'},
            ctx(entity),
        )
        self.assertEqual([r.field for r in rows], ['scheduled_end', 'scheduled_start'])

    def test_a_stage_only_change_gives_no_row(self):
        entity = make('model', 'M')
        meta = {'name': 'M', 'assumptions': ['a']}
        self.assertEqual(evaluate(entity, COMPLETE, meta, dict(meta), ctx(entity)), [])


class NoStageTest(TestCase):
    def test_no_stage_no_rows(self):
        for kind in ('team', 'catalog_model', 'catalog_dataset'):
            entity = make(kind, 'X')
            self.assertEqual(
                evaluate(entity, None, {'name': 'a'}, {'name': 'b'}, ctx(entity)), [], kind,
            )

    def test_a_kind_without_field_rules_is_never_locked_even_with_a_stage(self):
        entity = make('team', 'T')
        self.assertEqual(
            evaluate(entity, COMPLETE, {'name': 'a'}, {'name': 'b'}, ctx(entity)), [],
        )


class NonStructuralTest(TestCase):
    def test_never_produces_a_row(self):
        for kind in SAMPLE:
            entity = make(kind, 'E')
            types = import_module(f'{field_rules.__name__}.{kind}').TYPES
            for name, ftype in types.items():
                if ftype is not FieldType.NON_STRUCTURAL:
                    continue
                for stage in STAGES:
                    with self.subTest(kind=kind, field=name, stage=stage):
                        self.assertEqual(
                            evaluate(entity, stage, {name: 'a'}, {name: 'b'}, ctx(entity)), [],
                        )


class TaskStatusExceptionTest(TestCase):
    def setUp(self):
        self.task = make('task', 'T', {'name': 'T', 'status': 'PENDING'})

    def rows(self, stage, old, new):
        return evaluate(self.task, stage, {'status': old}, {'status': new}, ctx(self.task))

    def test_status_is_allowed_at_every_stage(self):
        for stage in STAGES:
            for old, new in (('PENDING', 'RUNNING'), ('RUNNING', 'SUCCESS'), ('FAILURE', 'PENDING')):
                for row in self.rows(stage, old, new):
                    self.assertNotEqual(row.impact, 'conflict', (stage, old, new))

    def test_a_change_that_does_not_leave_success_is_info(self):
        for stage in STAGES:
            rows = self.rows(stage, 'PENDING', 'RUNNING')
            self.assertEqual([(r.field, r.impact) for r in rows], [('status', 'info')], stage)

    def test_reopening_a_success_task_is_a_warning_at_every_stage(self):
        for stage in STAGES:
            rows = self.rows(stage, 'SUCCESS', 'PENDING')
            self.assertEqual([(r.field, r.impact) for r in rows], [('status', 'warning')], stage)

    def test_reopening_lists_the_model_run_and_dataset_of_the_task(self):
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'DS')
        EntityRelationship.objects.create(source=model_run, target=dataset, label='produced')
        EntityRelationship.objects.create(source=dataset, target=self.task, label='used')
        rows = self.rows(COMPLETE, 'SUCCESS', 'FAILURE')
        self.assertEqual(len(rows), 1)
        self.assertIn('MR', rows[0].message)
        self.assertIn('DS', rows[0].message)

    def test_the_task_status_row_is_registered_as_a_complete_editable_rule(self):
        self.assertIn('status', task_rules.RULES)
        self.assertIn('status', field_rules.complete_editable('task'))

    def test_status_with_another_changed_field_still_conflicts_on_the_other(self):
        rows = evaluate(
            self.task, COMPLETE, {'status': 'SUCCESS', 'input_datasets': []},
            {'status': 'PENDING', 'input_datasets': ['a']}, ctx(self.task),
        )
        self.assertEqual(
            sorted((r.field, r.impact) for r in rows),
            [('input_datasets', 'conflict'), ('status', 'warning')],
        )


class CompleteEditableTest(SimpleTestCase):
    def test_lists_the_non_structural_fields_and_the_allowed_exceptions(self):
        self.assertEqual(
            field_rules.complete_editable('task'),
            ['description', 'label', 'logs', 'name', 'notes', 'status'],
        )
        self.assertEqual(
            field_rules.complete_editable('project'), ['description', 'name', 'owner', 'title'],
        )
        self.assertEqual(
            field_rules.complete_editable('model'),
            ['description', 'display_name', 'modeling_team', 'name', 'other', 'type'],
        )

    def test_a_kind_without_rules_has_none(self):
        self.assertEqual(field_rules.complete_editable('team'), [])
