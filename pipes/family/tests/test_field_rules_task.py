"""Task field rules (ADR 0038 §4, task rows): one test per row and stage.

A task's stage follows its `status` (ADR 0037): PENDING is Planning, RUNNING and FAILURE are In
Progress, SUCCESS is Complete, and there is no stored mark. The field rules read the stage the task
has BEFORE a submit, so RUNNING -> SUCCESS is graded as In Progress and the task is Complete only
afterwards. `status` is allowed at every stage (leaving SUCCESS is a `warning` listing the model run
and dataset). `completion_date` is `info` in Planning and In Progress and a `conflict` when Complete.
`assignee`, `steps`, `source_code`, `input_parameters`, `output_values`, `input_datasets` and
`output_datasets` follow their type by stage; a dataset name newly listed that the task's model run
does not produce is the one `warning` of `TaskUpdatePolicy` (In Progress), never a second row for
the same list. `name`, `description`, `label`, `notes` and `logs` give no row and change while Complete.
The scheduled dates belong to the shared date rule.
"""
from datetime import date

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from pipes.domain.helpers.entity_update import apply_update, plan_update
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, entity_stage
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, complete_editable, complete_editable_labels, evaluate,
)
from pipes.family.contrib.default.policies.field_rules import task as task_rules
from pipes.family.contrib.default.schemas.task import TaskSchema
from pipes.family.models import Family

STAGES = (PLANNING, IN_PROGRESS, COMPLETE)
BY_STAGE = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
STATUS_OF_STAGE = {PLANNING: 'PENDING', IN_PROGRESS: 'RUNNING', COMPLETE: 'SUCCESS'}
TODAY = date(2026, 6, 1)

KEY_FIELDS = ('assignee', 'steps', 'source_code', 'input_parameters', 'output_values')
DATASET_LISTS = ('input_datasets', 'output_datasets')
NON_STRUCTURAL_FIELDS = ('name', 'description', 'label', 'notes', 'logs')
# A current and a different proposed value of each field.
VALUES = {
    'assignee': ({'first_name': 'Ann'}, {'first_name': 'Bob'}),
    'steps': ([{'name': 'a'}], [{'name': 'b'}]),
    'source_code': ({'branch': 'main'}, {'branch': 'release'}),
    'input_parameters': ({'tol': 1}, {'tol': 2}),
    'output_values': ({'rows': 1}, {'rows': 2}),
    'input_datasets': (['D1'], ['D2']),
    'output_datasets': (['D1'], ['D2']),
    'name': ('A', 'B'),
    'description': ('a', 'b'),
    'label': ('QAQC', 'Viz'),
    'notes': ('a', 'b'),
    'logs': ('s3://a', 's3://b'),
}


def ensure_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        },
    )


def valid_meta(name='T', **over):
    meta = {
        'name': name, 'label': 'QAQC', 'description': 'check', 'status': 'PENDING',
        'assignee': {
            'email': 'ann@example.org', 'first_name': 'Ann', 'last_name': 'Lee', 'organization': 'Org',
        },
        'steps': [{'name': 'Load', 'description': 'read'}],
        'scheduled_start': None, 'scheduled_end': None, 'completion_date': None,
        'source_code': {'location': 'https://example.org/repo.git', 'branch': 'main'},
        'input_datasets': ['D1'], 'input_parameters': {'tol': 1},
        'output_datasets': [], 'output_values': {'rows': 1},
        'logs': 's3://logs', 'notes': 'n',
    }
    meta.update(over)
    return meta


def make(kind, name=None, **metadata):
    ensure_family()
    name = name or kind
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    return entity


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def make_task(status='PENDING', name='T', **over):
    """A task under dataset `D1` of model run `MR`; returns the task (`.dataset`, `.model_run` set)."""
    meta = valid_meta(name, status=status, **over)
    task = make('task', name, **{k: v for k, v in meta.items() if k != 'name'})
    model_run = make('model_run', 'MR')
    dataset = make('dataset', 'D1')
    link(model_run, dataset, 'produced')
    link(dataset, task, 'used')
    task.model_run, task.dataset = model_run, dataset
    return task


def rows_for(task, stage, current, proposed):
    return evaluate(task, stage, current, proposed, Context(entity=task, today=TODAY))


def summary(rows):
    return [(r.field, r.impact) for r in rows]


class TaskStatusTest(TestCase):
    """`status` changes at every stage; leaving SUCCESS needs the confirm tick."""

    def setUp(self):
        self.task = make_task()

    def rows(self, stage, old, new):
        return rows_for(self.task, stage, {'status': old}, {'status': new})

    def test_pending_to_running_is_info(self):
        self.assertEqual(summary(self.rows(PLANNING, 'PENDING', 'RUNNING')), [('status', 'info')])

    def test_running_to_success_is_info(self):
        self.assertEqual(summary(self.rows(IN_PROGRESS, 'RUNNING', 'SUCCESS')), [('status', 'info')])

    def test_pending_to_success_is_info(self):
        self.assertEqual(summary(self.rows(PLANNING, 'PENDING', 'SUCCESS')), [('status', 'info')])

    def test_running_to_failure_and_back_is_info(self):
        self.assertEqual(summary(self.rows(IN_PROGRESS, 'RUNNING', 'FAILURE')), [('status', 'info')])
        self.assertEqual(summary(self.rows(IN_PROGRESS, 'FAILURE', 'RUNNING')), [('status', 'info')])

    def test_failure_to_running_is_info(self):
        rows = self.rows(IN_PROGRESS, 'FAILURE', 'RUNNING')
        self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                         [('status', 'info', self.task.pk)])

    def test_leaving_success_is_a_warning_for_every_target(self):
        for new in ('PENDING', 'RUNNING', 'FAILURE'):
            with self.subTest(new=new):
                rows = self.rows(COMPLETE, 'SUCCESS', new)
                self.assertEqual(summary(rows), [('status', 'warning')])
                self.assertEqual(rows[0].current_value, 'SUCCESS')

    def test_leaving_success_lists_the_model_run_and_the_dataset(self):
        message = self.rows(COMPLETE, 'SUCCESS', 'PENDING')[0].message
        self.assertIn("model run 'MR'", message)
        self.assertIn("dataset 'D1'", message)

    def test_staying_on_success_gives_no_row(self):
        self.assertEqual(self.rows(COMPLETE, 'SUCCESS', 'SUCCESS'), [])

    def test_status_is_never_a_conflict_at_any_stage(self):
        for stage in STAGES:
            for old in ('PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'):
                for new in ('PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'):
                    with self.subTest(stage=stage, old=old, new=new):
                        for row in self.rows(stage, old, new):
                            self.assertNotEqual(row.impact, 'conflict')

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(task_rules.RULES['status'].allowed_when_complete)
        self.assertIn('status', complete_editable('task'))


class TaskStatusEndToEndTest(TestCase):
    def test_pending_to_running_applies_without_the_tick(self):
        task = make_task('PENDING')
        proposed = valid_meta(status='RUNNING')
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('status', 'info')])
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(task, proposed).ok)
        self.assertEqual(entity_stage(Entity.objects.get(pk=task.pk)), IN_PROGRESS)

    def test_running_to_success_applies_and_the_task_is_complete_afterwards(self):
        task = make_task('RUNNING')
        self.assertEqual(entity_stage(task), IN_PROGRESS)
        proposed = valid_meta(status='SUCCESS')
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('status', 'info')])
        self.assertTrue(apply_update(task, proposed).ok)
        self.assertEqual(entity_stage(Entity.objects.get(pk=task.pk)), COMPLETE)

    def test_the_lock_reads_the_stage_before_the_submit(self):
        # RUNNING -> SUCCESS with a Key edit in one submit: graded as In Progress (a warning),
        # not as Complete (a conflict), although the task ends Complete.
        task = make_task('RUNNING')
        proposed = valid_meta(status='SUCCESS', steps=[{'name': 'New', 'description': ''}])
        plan = plan_update(task, proposed)
        self.assertEqual(sorted(summary(plan.impacts)), [('status', 'info'), ('steps', 'warning')])
        self.assertTrue(plan.can_apply)
        self.assertEqual(apply_update(task, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(task, proposed, confirm_warnings=True).ok)
        self.assertEqual(entity_stage(Entity.objects.get(pk=task.pk)), COMPLETE)

    def test_pending_to_success_with_a_completion_date_is_info_only(self):
        task = make_task('PENDING')
        proposed = valid_meta(status='SUCCESS', completion_date='2026-06-01T10:00:00')
        plan = plan_update(task, proposed)
        self.assertEqual(sorted(summary(plan.impacts)),
                         [('completion_date', 'info'), ('status', 'info')])
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(task, proposed).ok)
        self.assertEqual(entity_stage(Entity.objects.get(pk=task.pk)), COMPLETE)

    def test_reopening_needs_the_tick_and_writes_nothing_without_it(self):
        task = make_task('SUCCESS')
        proposed = valid_meta(status='PENDING')
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('status', 'warning')])
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)
        result = apply_update(task, proposed)
        self.assertEqual(result.reason, 'unconfirmed')
        self.assertEqual(Entity.objects.get(pk=task.pk).current_version.metadata['status'], 'SUCCESS')
        self.assertTrue(apply_update(task, proposed, confirm_warnings=True).ok)
        self.assertEqual(entity_stage(Entity.objects.get(pk=task.pk)), PLANNING)

    def test_failure_to_running_applies_without_the_tick(self):
        task = make_task('FAILURE')
        self.assertTrue(apply_update(task, valid_meta(status='RUNNING')).ok)

    def test_reopening_and_another_key_change_in_one_submit_conflicts(self):
        # The lock reads the stored stage (Complete): the reopen cannot carry another change.
        task = make_task('SUCCESS')
        proposed = valid_meta(status='RUNNING', steps=[{'name': 'New', 'description': ''}])
        plan = plan_update(task, proposed)
        self.assertEqual(sorted(summary(plan.impacts)), [('status', 'warning'), ('steps', 'conflict')])
        self.assertFalse(plan.can_apply)
        result = apply_update(task, proposed, confirm_warnings=True)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(Entity.objects.get(pk=task.pk).current_version.metadata['status'], 'SUCCESS')

    def test_reopening_with_a_non_structural_change_applies(self):
        task = make_task('SUCCESS')
        proposed = valid_meta(status='RUNNING', notes='reopened to fix a typo')
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('status', 'warning')])
        self.assertTrue(apply_update(task, proposed, confirm_warnings=True).ok)
        self.assertEqual(Entity.objects.get(pk=task.pk).current_version.metadata['notes'],
                         'reopened to fix a typo')


class TaskKeyFieldsTest(TestCase):
    """assignee, steps, source_code, input_parameters, output_values: the engine default by stage."""

    def setUp(self):
        self.task = make_task()

    def test_by_stage_for_every_key_field(self):
        for name in KEY_FIELDS:
            old, new = VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.task, stage, {name: old}, {name: new})
                    self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                     [(name, BY_STAGE[stage], self.task.pk)])

    def test_the_conflict_message_says_reopen(self):
        rows = rows_for(self.task, COMPLETE, {'assignee': {'first_name': 'Ann'}}, {'assignee': None})
        self.assertIn('Reopen', rows[0].message)

    def test_unchanged_gives_no_row(self):
        for name in KEY_FIELDS:
            old, _ = VALUES[name]
            with self.subTest(field=name):
                self.assertEqual(rows_for(self.task, COMPLETE, {name: old}, {name: old}), [])

    def test_they_are_key_fields_without_a_named_exception(self):
        for name in KEY_FIELDS:
            self.assertIs(task_rules.TYPES[name], FieldType.KEY)
            self.assertNotIn(name, task_rules.RULES)

    def test_a_task_below_a_pending_status_edits_at_planning_with_info_and_needs_no_tick(self):
        task = make_task('PENDING')
        plan = plan_update(task, valid_meta(steps=[{'name': 'x', 'description': ''}]))
        self.assertEqual(summary(plan.impacts), [('steps', 'info')])
        self.assertFalse(plan.needs_confirm)

    def test_a_running_task_edit_needs_the_tick(self):
        task = make_task('RUNNING')
        proposed = valid_meta(status='RUNNING', output_values={'rows': 9})
        self.assertEqual(summary(plan_update(task, proposed).impacts), [('output_values', 'warning')])
        self.assertEqual(apply_update(task, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(task, proposed, confirm_warnings=True).ok)

    def test_a_failed_task_is_in_progress(self):
        task = make_task('FAILURE')
        plan = plan_update(task, valid_meta(status='FAILURE', input_parameters={'tol': 5}))
        self.assertEqual(summary(plan.impacts), [('input_parameters', 'warning')])

    def test_a_success_task_conflicts(self):
        task = make_task('SUCCESS')
        proposed = valid_meta(status='SUCCESS', assignee=None)
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('assignee', 'conflict')])
        self.assertEqual(apply_update(task, proposed, confirm_warnings=True).reason, 'conflict')


class TaskCompletionDateTest(TestCase):
    """`completion_date`: no range rule, `info` while Planning or In Progress, `conflict` when Complete."""

    def setUp(self):
        self.task = make_task()

    def rows(self, stage, old=None, new='2026-06-01T10:00:00'):
        return rows_for(self.task, stage, {'completion_date': old}, {'completion_date': new})

    def test_planning_is_info(self):
        self.assertEqual(summary(self.rows(PLANNING)), [('completion_date', 'info')])

    def test_in_progress_is_info_not_the_generic_warning(self):
        self.assertEqual(summary(self.rows(IN_PROGRESS)), [('completion_date', 'info')])

    def test_complete_is_a_conflict(self):
        rows = self.rows(COMPLETE, old='2026-05-01T10:00:00')
        self.assertEqual(summary(rows), [('completion_date', 'conflict')])
        self.assertIn('Reopen', rows[0].message)
        self.assertEqual(rows[0].current_value, '2026-05-01T10:00:00')

    def test_clearing_the_date_is_a_change_too(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, old='2026-05-01T10:00:00', new=None)
                expected = 'conflict' if stage == COMPLETE else 'info'
                self.assertEqual(summary(rows), [('completion_date', expected)])

    def test_unchanged_gives_no_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, old='2026-05-01', new='2026-05-01'), [])

    def test_the_row_is_on_the_task(self):
        row = self.rows(PLANNING)[0]
        self.assertEqual((row.entity_id, row.kind, row.direction), (self.task.pk, 'task', 'upstream'))

    def test_the_type_stays_structural_and_the_rule_is_not_allowed_when_complete(self):
        self.assertIs(task_rules.TYPES['completion_date'], FieldType.STRUCTURAL)
        self.assertIn('completion_date', task_rules.RULES)
        self.assertFalse(getattr(task_rules.RULES['completion_date'], 'allowed_when_complete', False))
        self.assertNotIn('completion_date', complete_editable('task'))

    def test_a_running_task_edit_needs_no_tick(self):
        task = make_task('RUNNING')
        proposed = valid_meta(status='RUNNING', completion_date='2026-06-01T10:00:00')
        self.assertFalse(plan_update(task, proposed).needs_confirm)
        self.assertTrue(apply_update(task, proposed).ok)

    def test_a_complete_task_cannot_change_it(self):
        task = make_task('SUCCESS', completion_date='2026-05-01T10:00:00')
        proposed = valid_meta(status='SUCCESS', completion_date='2026-06-01T10:00:00')
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('completion_date', 'conflict')])
        self.assertEqual(apply_update(task, proposed, confirm_warnings=True).reason, 'conflict')


class TaskDatasetListsTest(TestCase):
    """`input_datasets` / `output_datasets`: Structural by stage; the unknown-dataset warning is the policy's."""

    def setUp(self):
        self.task = make_task('RUNNING', input_datasets=['D1'], output_datasets=[])

    def test_by_stage_when_every_name_is_known_or_removed(self):
        for name in DATASET_LISTS:
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.task, stage, {name: ['D1', 'D2']}, {name: ['D1']})
                    self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                     [(name, BY_STAGE[stage], self.task.pk)])

    def test_a_known_name_added_in_progress_is_the_generic_warning(self):
        other = make('dataset', 'D3')
        link(self.task.model_run, other, 'produced')
        plan = plan_update(self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'D3']))
        self.assertEqual(summary(plan.impacts), [('input_datasets', 'warning')])
        self.assertIn('Structural', plan.impacts[0].message)

    def test_an_unknown_name_in_progress_is_one_row_the_policy_row(self):
        plan = plan_update(self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'Missing']))
        self.assertEqual(len(plan.impacts), 1)
        (row,) = plan.impacts
        self.assertEqual((row.field, row.impact, row.current_value, row.entity_id),
                         ('input_datasets', 'warning', 'Missing', self.task.pk))
        self.assertEqual(row.message, "Dataset 'Missing' in input_datasets is not a dataset of model run 'MR'.")
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(apply_update(self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'Missing'])).reason,
                         'unconfirmed')

    def test_a_duplicated_unknown_name_is_one_warning(self):
        plan = plan_update(
            self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'Missing', 'Missing']),
        )
        self.assertEqual([(r.field, r.current_value, r.impact) for r in plan.impacts],
                         [('input_datasets', 'Missing', 'warning')])

    def test_added_names_lists_each_new_name_once_in_order(self):
        from pipes.family.common.policies import added_names
        self.assertEqual(
            added_names({'l': ['a']}, {'l': ['b', 'a', 'c', 'b', 'c']}, 'l'), ['b', 'c'],
        )

    def test_output_list_with_an_unknown_name_is_one_row(self):
        plan = plan_update(self.task, valid_meta(status='RUNNING', output_datasets=['Missing']))
        self.assertEqual([(r.field, r.current_value, r.impact) for r in plan.impacts],
                         [('output_datasets', 'Missing', 'warning')])

    def test_known_and_unknown_names_added_together_are_the_unknown_warning_and_one_generic_row(self):
        other = make('dataset', 'D3')
        link(self.task.model_run, other, 'produced')
        plan = plan_update(self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'D3', 'Missing']))
        by_value = {r.current_value: r for r in plan.impacts}
        self.assertEqual(len(plan.impacts), 2)
        self.assertEqual(by_value['Missing'].message,
                         "Dataset 'Missing' in input_datasets is not a dataset of model run 'MR'.")
        generic = next(r for r in plan.impacts if r.current_value != 'Missing')
        self.assertEqual((generic.field, generic.impact), ('input_datasets', 'warning'))
        self.assertIn('Structural', generic.message)

    def test_an_unknown_name_added_while_another_is_removed_keeps_both_parts_visible(self):
        task = make_task('RUNNING', name='UR', input_datasets=['D1', 'Gone'])
        plan = plan_update(task, valid_meta('UR', status='RUNNING', input_datasets=['D1', 'Missing']))
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(len(plan.impacts), 2)
        unknown = [r for r in plan.impacts if 'not a dataset of model run' in r.message]
        generic = [r for r in plan.impacts if 'Structural' in r.message]
        # One warning for the unknown name (never two) and one generic row for the rest of the change.
        self.assertEqual([r.current_value for r in unknown], ['Missing'])
        self.assertEqual(len(generic), 1)
        self.assertEqual([r.impact for r in plan.impacts], ['warning', 'warning'])

    def test_an_unknown_name_added_beside_a_reorder_gets_the_generic_row_too(self):
        task = make_task('RUNNING', name='UO', input_datasets=['D1', 'D3'])
        link(task.model_run, make('dataset', 'D3'), 'produced')
        plan = plan_update(task, valid_meta('UO', status='RUNNING', input_datasets=['D3', 'D1', 'Missing']))
        self.assertEqual(len(plan.impacts), 2)
        self.assertEqual(sum('Structural' in r.message for r in plan.impacts), 1)

    def test_both_lists_changed_each_get_their_own_row(self):
        proposed = valid_meta(status='RUNNING', input_datasets=['D1', 'Missing'], output_datasets=['D1'])
        by_field = {r.field: r for r in plan_update(self.task, proposed).impacts}
        # input list: an unknown name (the policy row); output list: a known name (the generic row).
        self.assertEqual(sorted(by_field), ['input_datasets', 'output_datasets'])
        self.assertEqual(by_field['input_datasets'].current_value, 'Missing')
        self.assertIn('Structural', by_field['output_datasets'].message)

    def test_planning_is_info_for_an_unknown_name(self):
        task = make_task('PENDING', input_datasets=['D1'])
        plan = plan_update(task, valid_meta(status='PENDING', input_datasets=['D1', 'Missing']))
        self.assertEqual(summary(plan.impacts), [('input_datasets', 'info')])

    def test_complete_is_a_conflict_for_an_unknown_name(self):
        task = make_task('SUCCESS', input_datasets=['D1'])
        proposed = valid_meta(status='SUCCESS', input_datasets=['D1', 'Missing'])
        plan = plan_update(task, proposed)
        self.assertEqual(summary(plan.impacts), [('input_datasets', 'conflict')])
        self.assertEqual(apply_update(task, proposed, confirm_warnings=True).reason, 'conflict')

    def test_a_reorder_is_a_change_graded_by_stage(self):
        for name in DATASET_LISTS:
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.task, stage, {name: ['D1', 'D2']}, {name: ['D2', 'D1']})
                    self.assertEqual(summary(rows), [(name, BY_STAGE[stage])])

    def test_a_reorder_of_known_names_through_the_plan_is_the_generic_warning(self):
        task = make_task('RUNNING', name='R', input_datasets=['D1', 'D3'])
        link(task.model_run, make('dataset', 'D3'), 'produced')
        plan = plan_update(task, valid_meta('R', status='RUNNING', input_datasets=['D3', 'D1']))
        self.assertEqual(summary(plan.impacts), [('input_datasets', 'warning')])

    def test_a_name_unknown_to_one_of_two_model_runs_is_the_policy_row_only(self):
        run2 = make('model_run', 'MR2')
        d2 = make('dataset', 'DX')
        link(run2, d2, 'produced')
        link(d2, self.task, 'used')
        plan = plan_update(self.task, valid_meta(status='RUNNING', input_datasets=['D1', 'DX']))
        self.assertEqual([(r.field, r.current_value) for r in plan.impacts], [('input_datasets', 'DX')])
        self.assertIn("'MR'", plan.impacts[0].message)

    def test_removing_a_name_in_progress_is_the_generic_warning(self):
        task = make_task('RUNNING', name='R2', input_datasets=['D1', 'Gone'])
        plan = plan_update(task, valid_meta('R2', status='RUNNING', input_datasets=['D1']))
        self.assertEqual(summary(plan.impacts), [('input_datasets', 'warning')])

    def test_the_rules_are_registered_and_not_allowed_when_complete(self):
        for name in DATASET_LISTS:
            self.assertIs(task_rules.TYPES[name], FieldType.STRUCTURAL)
            self.assertIn(name, task_rules.RULES)
            self.assertFalse(getattr(task_rules.RULES[name], 'allowed_when_complete', False))
            self.assertNotIn(name, complete_editable('task'))

    def test_queries_do_not_grow_with_the_datasets_of_the_model_run(self):
        def count(extra):
            task = make_task('RUNNING', name=f'Q{extra}')
            for i in range(extra):
                link(task.model_run, make('dataset', f'X{extra}-{i}'), 'produced')
            ctx = Context(entity=task, today=TODAY)
            with CaptureQueriesContext(connection) as queries:
                evaluate(task, IN_PROGRESS, {'input_datasets': ['D1'], 'output_datasets': []},
                         {'input_datasets': ['D1', 'Missing'], 'output_datasets': ['Missing2']}, ctx)
            return len(queries)

        self.assertEqual(count(1), count(8))


class TaskNonStructuralFieldsTest(TestCase):
    def setUp(self):
        self.task = make_task()

    def test_no_row_at_any_stage(self):
        for name in NON_STRUCTURAL_FIELDS:
            old, new = VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertEqual(rows_for(self.task, stage, {name: old}, {name: new}), [])
            self.assertIs(task_rules.TYPES[name], FieldType.NON_STRUCTURAL)
            self.assertNotIn(name, task_rules.RULES)

    def test_a_complete_task_takes_them_all_in_one_submit(self):
        task = make_task('SUCCESS')
        proposed = valid_meta(
            'Renamed', status='SUCCESS', description='new', label='Viz', notes='x', logs='s3://z',
        )
        plan = plan_update(task, proposed)
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(task, proposed).ok)
        stored = Entity.objects.get(pk=task.pk)
        self.assertEqual(stored.name, 'Renamed')
        self.assertEqual(stored.current_version.metadata['label'], 'Viz')
        self.assertEqual(entity_stage(stored), COMPLETE)


class TaskDatesTest(TestCase):
    """The scheduled dates belong to the shared date rule: one row, no generic Structural row."""

    def test_a_planning_edit_with_no_dated_ancestor_is_one_row_from_the_date_rule(self):
        task = make_task('PENDING')
        rows = rows_for(task, PLANNING, {'scheduled_end': None}, {'scheduled_end': '2026-09-01'})
        self.assertEqual(summary(rows), [('scheduled_end', 'info')])
        self.assertNotIn('Structural', rows[0].message)

    def test_both_dates_changed_are_two_rows(self):
        task = make_task('PENDING')
        rows = rows_for(task, PLANNING, {}, {'scheduled_start': '2026-08-01', 'scheduled_end': '2026-09-01'})
        self.assertEqual(sorted(summary(rows)),
                         [('scheduled_end', 'info'), ('scheduled_start', 'info')])

    def test_a_complete_task_conflicts_on_a_date_change(self):
        task = make_task('SUCCESS')
        rows = rows_for(task, COMPLETE, {'scheduled_end': '2026-08-01'}, {'scheduled_end': '2026-09-01'})
        self.assertEqual(summary(rows), [('scheduled_end', 'conflict')])

    def test_the_date_fields_have_no_named_task_rule(self):
        self.assertNotIn('scheduled_start', task_rules.RULES)
        self.assertNotIn('scheduled_end', task_rules.RULES)

    def test_a_date_outside_the_model_range_is_the_upward_rule_in_progress(self):
        task = make_task('RUNNING')
        model = make('model', 'M', scheduled_start='2026-01-01', scheduled_end='2026-12-31')
        link(model, task.model_run, 'performs')
        rows = rows_for(task, IN_PROGRESS, {'scheduled_end': '2026-06-30'}, {'scheduled_end': '2027-03-01'})
        self.assertEqual(summary(rows), [('scheduled_end', 'warning')])


class TaskCoverageTest(TestCase):
    def test_every_schema_field_has_a_type(self):
        self.assertEqual(set(TaskSchema.model_fields) - set(task_rules.TYPES), set())

    def test_every_schema_field_is_covered_by_these_tests(self):
        covered = (
            set(KEY_FIELDS) | set(DATASET_LISTS) | set(NON_STRUCTURAL_FIELDS)
            | {'status', 'completion_date', 'scheduled_start', 'scheduled_end'}
        )
        self.assertEqual(set(TaskSchema.model_fields) - covered, set())

    def test_the_types_of_the_adr_table(self):
        types = task_rules.TYPES
        self.assertEqual({n for n, t in types.items() if t is FieldType.NON_STRUCTURAL},
                         set(NON_STRUCTURAL_FIELDS))
        self.assertEqual({n for n, t in types.items() if t is FieldType.KEY},
                         set(KEY_FIELDS) | {'status'})
        self.assertEqual({n for n, t in types.items() if t is FieldType.STRUCTURAL},
                         set(DATASET_LISTS) | {'scheduled_start', 'scheduled_end', 'completion_date'})


class TaskCompleteEditableTest(TestCase):
    EXPECTED = ['description', 'label', 'logs', 'name', 'notes', 'status']

    def test_the_non_structural_fields_plus_status(self):
        self.assertEqual(complete_editable('task'), self.EXPECTED)

    def test_labels_are_the_names_with_spaces(self):
        self.assertEqual(complete_editable_labels('task'), self.EXPECTED)

    def test_the_only_marked_exception_is_status(self):
        marked = {n for n, r in task_rules.RULES.items() if getattr(r, 'allowed_when_complete', False)}
        self.assertEqual(marked, {'status'})

    def test_every_other_field_conflicts_while_complete(self):
        task = Entity(family='default', kind='task', name='T')
        for name in task_rules.TYPES:
            if name in complete_editable('task'):
                continue
            with self.subTest(field=name):
                rows = evaluate(task, COMPLETE, {name: 'a'}, {name: 'b'}, Context(today=TODAY))
                self.assertIn('conflict', [r.impact for r in rows])

    def test_every_editable_field_does_not_conflict_while_complete(self):
        task = Entity(family='default', kind='task', name='T')
        for name in complete_editable('task'):
            with self.subTest(field=name):
                rows = evaluate(task, COMPLETE, {name: 'SUCCESS'}, {name: 'b'}, Context(today=TODAY))
                self.assertNotIn('conflict', [r.impact for r in rows])
