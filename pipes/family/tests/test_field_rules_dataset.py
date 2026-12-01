"""Dataset field rules (ADR 0038 §4, dataset rows): one test per row and stage.

A dataset is In Progress from creation until it is marked Complete (ADR 0037 §2); Planning is
reachable only by calling `evaluate` directly. `hash_value` is the data-changed signal: it is a
`warning` while no task under the dataset has started, a `conflict` once a task is In Progress or
Complete, and a `conflict` on a Complete dataset. `name` is allowed at every stage as `info` and
keeps the task-list warning of `DatasetUpdatePolicy`. The other Key fields follow the stage;
the Non-structural fields (including `location`) never give a row and change while Complete.
Handoff consumers of a dataset are not detected (handoffs name models, not datasets).
"""
from datetime import date

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from pipes.domain.helpers.entity_update import apply_update, plan_update
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, entity_stage
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, complete_editable, complete_editable_labels, evaluate,
)
from pipes.family.contrib.default.policies.field_rules import dataset as dataset_rules
from pipes.family.contrib.default.schemas.dataset import DatasetSchema
from pipes.family.models import Family

STAGES = (PLANNING, IN_PROGRESS, COMPLETE)
BY_STAGE = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
TODAY = date(2026, 6, 1)

KEY_FIELDS = (
    'version', 'data_format', 'schema_info', 'weather_years', 'model_years', 'units',
    'temporal_info', 'spatial_info', 'scenarios', 'sensitivities', 'source_code',
)
NON_STRUCTURAL_FIELDS = (
    'display_name', 'description', 'previous_version', 'location', 'registration_author',
    'relevant_links', 'comments', 'resource_url', 'other',
)
# A current and a different proposed value of each non-name field.
VALUES = {
    'version': ('v1', 'v2'),
    'data_format': ('csv', 'parquet'),
    'schema_info': ('a', 'b'),
    'weather_years': ([2007], [2012]),
    'model_years': ([2030], [2040]),
    'units': (['MW'], ['MWh']),
    'temporal_info': ({'extent': '2030'}, {'extent': '2035'}),
    'spatial_info': ({'extent': 'CONUS'}, {'extent': 'WECC'}),
    'scenarios': (['base'], ['high']),
    'sensitivities': (['s1'], ['s2']),
    'source_code': ({'branch': 'main'}, {'branch': 'release'}),
    'display_name': ('A', 'B'),
    'description': ('a', 'b'),
    'previous_version': ('v0', 'v1'),
    'location': ({'bucket': 'a'}, {'bucket': 'b'}),
    'registration_author': ({'first_name': 'Ann'}, {'first_name': 'Bob'}),
    'relevant_links': (['https://a.org'], ['https://b.org']),
    'comments': ('a', 'b'),
    'resource_url': ('https://a.org', 'https://b.org'),
    'other': ({'k': 1}, {'k': 2}),
}


def ensure_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        },
    )


def valid_meta(name='D', **over):
    meta = {
        'name': name, 'display_name': 'D', 'description': 'd', 'version': 'v1', 'hash_value': 'h1',
        'previous_version': 'v0', 'data_format': 'csv', 'schema_info': 's',
        'location': {'bucket': 's3://data'},
        'registration_author': {
            'email': 'ann@example.org', 'first_name': 'Ann', 'last_name': 'Lee', 'organization': 'Org',
        },
        'weather_years': [2007], 'model_years': [2030], 'units': ['MW'],
        'temporal_info': {'extent': '2030'}, 'spatial_info': {'extent': 'CONUS'},
        'scenarios': ['base'], 'sensitivities': ['s1'],
        'source_code': {'location': 'https://example.org/repo.git', 'branch': 'main'},
        'relevant_links': ['https://a.org'], 'comments': 'c', 'resource_url': 'https://a.org',
        'other': {'k': 1},
    }
    meta.update(over)
    return meta


def make(kind, name=None, complete=False, **metadata):
    ensure_family()
    name = name or kind
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    if complete:
        entity.completed_at = timezone.now()
        entity.save()
        entity = Entity.objects.get(pk=entity.pk)
    return entity


def make_dataset(name='D', complete=False, **over):
    return make('dataset', name, complete=complete, **{k: v for k, v in valid_meta(name, **over).items() if k != 'name'})


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def add_task(dataset, name='T', status=None, **metadata):
    if status is not None:
        metadata['status'] = status
    task = make('task', name, **metadata)
    link(dataset, task, 'used')
    return task


def rows_for(entity, stage, current, proposed):
    return evaluate(entity, stage, current, proposed, Context(entity=entity, today=TODAY))


def hash_rows(entity, stage, old='h1', new='h2'):
    return rows_for(entity, stage, {'hash_value': old}, {'hash_value': new})


class DatasetHashValueTest(TestCase):
    """The data-changed signal: graded by the dataset's stage and the stage of the tasks under it."""

    def setUp(self):
        self.dataset = make_dataset()

    def test_in_progress_with_no_task_is_a_warning(self):
        rows = hash_rows(self.dataset, IN_PROGRESS)
        self.assertEqual([(r.field, r.impact, r.entity_id, r.kind) for r in rows],
                         [('hash_value', 'warning', self.dataset.pk, 'dataset')])

    def test_the_row_shows_the_old_and_the_new_hash(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                row = hash_rows(self.dataset, stage, old='abc111', new='def222')[0]
                self.assertEqual(row.current_value, 'abc111')
                self.assertIn('abc111', row.message)
                self.assertIn('def222', row.message)

    def test_a_task_that_has_not_started_keeps_the_warning(self):
        add_task(self.dataset, 'Pending', status='PENDING')
        add_task(self.dataset, 'No status')
        rows = hash_rows(self.dataset, IN_PROGRESS)
        self.assertEqual([r.impact for r in rows], ['warning'])
        self.assertNotIn('create a new dataset version', rows[0].message)

    def test_a_running_task_makes_it_a_conflict(self):
        add_task(self.dataset, 'Runner', status='RUNNING')
        rows = hash_rows(self.dataset, IN_PROGRESS)
        self.assertEqual([r.impact for r in rows], ['conflict'])
        self.assertIn('create a new dataset version', rows[0].message)
        self.assertIn('Runner', rows[0].message)

    def test_a_failed_task_counts_as_started(self):
        add_task(self.dataset, 'Failed', status='FAILURE')
        self.assertEqual([r.impact for r in hash_rows(self.dataset, IN_PROGRESS)], ['conflict'])

    def test_a_complete_task_makes_it_a_conflict(self):
        add_task(self.dataset, 'Done', status='SUCCESS')
        rows = hash_rows(self.dataset, IN_PROGRESS)
        self.assertEqual([r.impact for r in rows], ['conflict'])
        self.assertIn('create a new dataset version', rows[0].message)

    def test_one_started_task_among_pending_ones_is_enough(self):
        add_task(self.dataset, 'A', status='PENDING')
        add_task(self.dataset, 'B', status='SUCCESS')
        add_task(self.dataset, 'C', status='PENDING')
        rows = hash_rows(self.dataset, IN_PROGRESS)
        self.assertEqual([r.impact for r in rows], ['conflict'])
        self.assertIn('B', rows[0].message)
        self.assertNotIn("'A'", rows[0].message)

    def test_the_started_tasks_listed_are_cut_after_ten(self):
        for i in range(12):
            add_task(self.dataset, f'T{i:02d}', status='RUNNING')
        message = hash_rows(self.dataset, IN_PROGRESS)[0].message
        self.assertIn('T09', message)
        self.assertNotIn('T10', message)
        self.assertIn('and 2 more', message)

    def test_a_task_of_another_dataset_is_not_a_dependent(self):
        other = make_dataset('Other')
        add_task(other, 'Elsewhere', status='RUNNING')
        self.assertEqual([r.impact for r in hash_rows(self.dataset, IN_PROGRESS)], ['warning'])

    def test_a_complete_dataset_is_a_conflict_naming_a_new_version(self):
        dataset = make_dataset('Done', complete=True)
        rows = hash_rows(dataset, COMPLETE)
        self.assertEqual([(r.field, r.impact) for r in rows], [('hash_value', 'conflict')])
        self.assertIn('create a new dataset version', rows[0].message)

    def test_a_complete_dataset_conflicts_whatever_its_tasks_are(self):
        dataset = make_dataset('Done', complete=True)
        add_task(dataset, 'Pending', status='PENDING')
        self.assertEqual([r.impact for r in hash_rows(dataset, COMPLETE)], ['conflict'])

    def test_planning_is_info(self):
        rows = hash_rows(self.dataset, PLANNING)
        self.assertEqual([(r.field, r.impact) for r in rows], [('hash_value', 'info')])

    def test_planning_ignores_started_tasks(self):
        add_task(self.dataset, 'Runner', status='RUNNING')
        self.assertEqual([r.impact for r in hash_rows(self.dataset, PLANNING)], ['info'])

    def test_unchanged_hash_gives_no_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(hash_rows(self.dataset, stage, old='h1', new='h1'), [])

    def test_a_difference_of_surrounding_whitespace_is_a_change_at_every_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                for old, new in (('h1', '  h1\n'), (' h1 ', 'h1'), ('h1', 'h1 ')):
                    rows = hash_rows(self.dataset, stage, old=old, new=new)
                    self.assertEqual([(r.field, r.impact) for r in rows],
                                     [('hash_value', 'conflict' if stage == COMPLETE else
                                       ('info' if stage == PLANNING else 'warning'))])

    def test_the_row_for_a_whitespace_change_shows_the_exact_values(self):
        message = hash_rows(self.dataset, IN_PROGRESS, old='abc', new='abc ')[0].message
        self.assertIn("'abc '", message)

    def test_a_difference_of_case_is_a_change(self):
        rows = hash_rows(self.dataset, IN_PROGRESS, old='abc', new='ABC')
        self.assertEqual([r.impact for r in rows], ['warning'])

    def test_a_difference_inside_the_value_is_a_change(self):
        self.assertEqual([r.impact for r in hash_rows(self.dataset, IN_PROGRESS, old='a b', new='ab')],
                         ['warning'])

    def test_an_empty_hash_and_a_missing_hash_are_the_same(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(rows_for(self.dataset, stage, {'hash_value': ''}, {}), [])
                self.assertEqual(rows_for(self.dataset, stage, {}, {'hash_value': ''}), [])

    def test_adding_or_dropping_a_hash_is_a_change(self):
        self.assertEqual([r.impact for r in rows_for(self.dataset, IN_PROGRESS, {}, {'hash_value': 'h2'})],
                         ['warning'])
        self.assertEqual([r.impact for r in rows_for(self.dataset, IN_PROGRESS, {'hash_value': 'h1'}, {})],
                         ['warning'])

    def test_the_rule_is_not_allowed_when_complete(self):
        self.assertFalse(getattr(dataset_rules.RULES['hash_value'], 'allowed_when_complete', False))

    def test_queries_do_not_grow_with_the_number_of_tasks(self):
        def count(task_count):
            dataset = make_dataset(f'Q{task_count}')
            for i in range(task_count):
                add_task(dataset, f'Q{task_count}-{i}', status='RUNNING' if i == 0 else 'PENDING')
            with CaptureQueriesContext(connection) as queries:
                hash_rows(dataset, IN_PROGRESS)
            return len(queries)

        self.assertEqual(count(2), count(10))


class DatasetNameTest(TestCase):
    def setUp(self):
        self.dataset = make_dataset()

    def test_one_info_row_at_every_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = rows_for(self.dataset, stage, {'name': 'D'}, {'name': 'E'})
                self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                 [('name', 'info', self.dataset.pk)])
                self.assertEqual(rows[0].current_value, 'D')

    def test_unchanged_name_gives_no_row(self):
        self.assertEqual(rows_for(self.dataset, COMPLETE, {'name': 'D'}, {'name': 'D'}), [])

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(dataset_rules.RULES['name'].allowed_when_complete)


class DatasetRenameComposesWithTaskWarningTest(TestCase):
    """A rename of an In Progress dataset: one info row on the dataset plus the task-list warnings."""

    def setUp(self):
        self.model_run = make('model_run', 'MR')
        self.dataset = make_dataset('Old')
        link(self.model_run, self.dataset, 'produced')
        self.reader = add_task(self.dataset, 'Reader', status='PENDING',
                               input_datasets=['Old'], output_datasets=[])

    def rows(self, plan):
        return sorted((r.kind, r.entity_name, r.field, r.impact) for r in plan.impacts)

    def test_in_progress_rename_is_one_info_row_plus_one_warning_per_listing_task(self):
        add_task(self.dataset, 'Writer', status='PENDING', input_datasets=[], output_datasets=['Old'])
        plan = plan_update(self.dataset, valid_meta('New'))
        self.assertEqual(self.rows(plan), [
            ('dataset', 'Old', 'name', 'info'),
            ('task', 'Reader', 'input_datasets', 'warning'),
            ('task', 'Writer', 'output_datasets', 'warning'),
        ])
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)

    def test_the_rename_is_not_duplicated_for_a_task_listing_the_name_twice(self):
        add_task(self.dataset, 'Both', status='PENDING', input_datasets=['Old'], output_datasets=['Old'])
        plan = plan_update(self.dataset, valid_meta('New'))
        names = [(r.kind, r.entity_name, r.field) for r in plan.impacts]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len([r for r in plan.impacts if r.kind == 'dataset']), 1)

    def test_the_rename_needs_the_confirm_tick_when_a_task_lists_the_name(self):
        proposed = valid_meta('New')
        refused = apply_update(self.dataset, proposed)
        self.assertFalse(refused.ok)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertTrue(apply_update(self.dataset, proposed, confirm_warnings=True).ok)

    def test_a_rename_no_task_lists_is_one_info_row_and_needs_no_confirm(self):
        quiet = make_dataset('Quiet')
        link(self.model_run, quiet, 'produced')
        add_task(quiet, 'Other', status='PENDING', input_datasets=['Keep'], output_datasets=[])
        plan = plan_update(quiet, valid_meta('Quieter'))
        self.assertEqual(self.rows(plan), [('dataset', 'Quiet', 'name', 'info')])
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(quiet, valid_meta('Quieter')).ok)

    def test_a_complete_rename_is_one_info_row_with_no_task_warning(self):
        dataset = make_dataset('Done', complete=True)
        link(self.model_run, dataset, 'produced')
        add_task(dataset, 'Reader2', status='SUCCESS', input_datasets=['Done'], output_datasets=[])
        plan = plan_update(dataset, valid_meta('Done2'))
        self.assertEqual(self.rows(plan), [('dataset', 'Done', 'name', 'info')])
        self.assertTrue(plan.can_apply)
        self.assertTrue(apply_update(dataset, valid_meta('Done2')).ok)


class DatasetKeyFieldsTest(TestCase):
    """The other Key fields follow the engine default: info, warning, conflict by stage."""

    def setUp(self):
        self.dataset = make_dataset()

    def test_by_stage_for_every_key_field(self):
        for name in KEY_FIELDS:
            old, new = VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    rows = rows_for(self.dataset, stage, {name: old}, {name: new})
                    self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                     [(name, BY_STAGE[stage], self.dataset.pk)])

    def test_the_conflict_message_says_reopen(self):
        rows = rows_for(self.dataset, COMPLETE, {'version': 'v1'}, {'version': 'v2'})
        self.assertIn('Reopen', rows[0].message)
        self.assertEqual(rows[0].current_value, 'v1')

    def test_unchanged_gives_no_row(self):
        for name in KEY_FIELDS:
            old, _ = VALUES[name]
            with self.subTest(field=name):
                self.assertEqual(rows_for(self.dataset, COMPLETE, {name: old}, {name: old}), [])

    def test_they_are_key_fields_without_a_named_exception(self):
        for name in KEY_FIELDS:
            self.assertIs(dataset_rules.TYPES[name], FieldType.KEY)
            self.assertNotIn(name, dataset_rules.RULES)

    def test_every_key_field_of_the_schema_is_covered(self):
        schema_fields = set(DatasetSchema.model_fields)
        keys = {n for n, t in dataset_rules.TYPES.items() if t is FieldType.KEY}
        # `name` is a Key field with its own rule; the rest are exercised above.
        self.assertEqual(keys, set(KEY_FIELDS) | {'name'})
        self.assertTrue(keys <= schema_fields)
        self.assertEqual(set(dataset_rules.TYPES) - {'hash_value'},
                         set(KEY_FIELDS) | set(NON_STRUCTURAL_FIELDS) | {'name'})

    def test_every_schema_field_has_a_type(self):
        self.assertEqual(set(DatasetSchema.model_fields) - set(dataset_rules.TYPES), set())

    def test_every_schema_field_is_covered_by_these_tests(self):
        covered = set(KEY_FIELDS) | set(NON_STRUCTURAL_FIELDS) | {'name', 'hash_value'}
        self.assertEqual(set(DatasetSchema.model_fields) - covered, set())


class DatasetNonStructuralFieldsTest(TestCase):
    def setUp(self):
        self.dataset = make_dataset()

    def test_no_row_at_any_stage(self):
        for name in NON_STRUCTURAL_FIELDS:
            old, new = VALUES[name]
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertEqual(rows_for(self.dataset, stage, {name: old}, {name: new}), [])
            self.assertIs(dataset_rules.TYPES[name], FieldType.NON_STRUCTURAL)
            self.assertNotIn(name, dataset_rules.RULES)

    def test_location_with_an_unchanged_hash_gives_no_row_while_complete(self):
        dataset = make_dataset('Done', complete=True)
        current = {'hash_value': 'h1', 'location': {'bucket': 'a'}}
        proposed = {'hash_value': 'h1', 'location': {'bucket': 'b'}}
        self.assertEqual(rows_for(dataset, COMPLETE, current, proposed), [])


class DatasetHashAndLocationTogetherTest(TestCase):
    """A hash change and a location change in one submit: the hash row grades the plan."""

    def test_in_progress_the_plan_has_the_hash_warning_and_both_changes(self):
        dataset = make_dataset()
        plan = plan_update(dataset, valid_meta(hash_value='h2', location={'bucket': 'new'}))
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'warning')])
        self.assertEqual({row['field'] for row in plan.change_summary}, {'hash_value', 'location'})
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)

    def test_a_started_task_makes_the_whole_submit_a_conflict(self):
        dataset = make_dataset()
        add_task(dataset, 'Runner', status='RUNNING')
        proposed = valid_meta(hash_value='h2', location={'bucket': 'new'})
        plan = plan_update(dataset, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'conflict')])
        self.assertFalse(plan.can_apply)
        result = apply_update(dataset, proposed, confirm_warnings=True)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(dataset.current_version.metadata, valid_meta())

    def test_a_complete_dataset_conflicts_on_the_hash(self):
        dataset = make_dataset('Done', complete=True)
        plan = plan_update(dataset, valid_meta('Done', hash_value='h2', location={'bucket': 'new'}))
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'conflict')])
        self.assertFalse(plan.can_apply)


class DatasetHashWhitespaceEndToEndTest(TestCase):
    """The hash is compared exactly: what is posted is what would be stored."""

    def test_a_complete_dataset_refuses_a_trailing_space_and_writes_nothing(self):
        dataset = make_dataset('Done', complete=True, hash_value='abc')
        proposed = valid_meta('Done', hash_value='abc ')
        plan = plan_update(dataset, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'conflict')])
        self.assertFalse(plan.can_apply)
        result = apply_update(dataset, proposed, confirm_warnings=True)
        self.assertEqual(result.reason, 'conflict')
        self.assertEqual(Entity.objects.get(pk=dataset.pk).current_version.metadata['hash_value'], 'abc')

    def test_a_started_task_refuses_a_trailing_newline(self):
        dataset = make_dataset('D2', hash_value='abc')
        add_task(dataset, 'Runner', status='RUNNING')
        proposed = valid_meta('D2', hash_value='abc\n')
        plan = plan_update(dataset, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'conflict')])
        self.assertEqual(apply_update(dataset, proposed, confirm_warnings=True).reason, 'conflict')
        self.assertEqual(dataset.current_version.metadata['hash_value'], 'abc')

    def test_with_no_started_task_it_is_a_warning_stored_as_posted_after_the_tick(self):
        dataset = make_dataset('D3', hash_value='abc')
        proposed = valid_meta('D3', hash_value='abc ')
        plan = plan_update(dataset, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('hash_value', 'warning')])
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(apply_update(dataset, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(dataset, proposed, confirm_warnings=True).ok)
        self.assertEqual(Entity.objects.get(pk=dataset.pk).current_version.metadata['hash_value'], 'abc ')

    def test_a_missing_hash_and_an_empty_one_are_still_equal(self):
        dataset = make_dataset('D4', hash_value='')
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(rows_for(dataset, stage, {'hash_value': ''}, {}), [])
                self.assertEqual(rows_for(dataset, stage, {}, {'hash_value': ''}), [])


class DatasetEndToEndTest(TestCase):
    def test_a_new_dataset_is_in_progress_and_a_key_edit_needs_the_tick(self):
        dataset = make_dataset()
        self.assertEqual(entity_stage(dataset), IN_PROGRESS)
        proposed = valid_meta(version='v2')
        plan = plan_update(dataset, proposed)
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(apply_update(dataset, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(dataset, proposed, confirm_warnings=True).ok)

    def test_a_location_only_edit_applies_with_no_warning(self):
        dataset = make_dataset()
        proposed = valid_meta(location={'bucket': 's3://moved'})
        plan = plan_update(dataset, proposed)
        self.assertEqual(plan.impacts, [])
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(dataset, proposed).ok)
        self.assertEqual(dataset.current_version.metadata['location'], {'bucket': 's3://moved'})

    def test_a_hash_edit_with_no_started_task_applies_after_the_tick(self):
        dataset = make_dataset()
        proposed = valid_meta(hash_value='h2')
        self.assertEqual(apply_update(dataset, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(dataset, proposed, confirm_warnings=True).ok)

    def test_a_complete_dataset_takes_only_the_non_structural_fields_and_the_name(self):
        dataset = make_dataset('Done', complete=True)
        self.assertEqual(entity_stage(dataset), COMPLETE)
        ok = valid_meta('Done2', description='New', location={'bucket': 'moved'}, comments='x')
        self.assertTrue(apply_update(dataset, ok).ok)
        current = Entity.objects.get(pk=dataset.pk).current_version.metadata
        for name, value in (('hash_value', 'h9'), ('version', 'v9'), ('units', ['kW']),
                            ('source_code', {'branch': 'x'})):
            with self.subTest(field=name):
                plan = plan_update(dataset, {**current, name: value})
                self.assertFalse(plan.can_apply)
                self.assertEqual(
                    apply_update(dataset, {**current, name: value}, confirm_warnings=True).reason,
                    'conflict',
                )


class DatasetCompleteEditableTest(TestCase):
    NON_STRUCTURAL_AND_NAME = sorted(NON_STRUCTURAL_FIELDS + ('name',))

    def test_the_non_structural_fields_plus_name(self):
        self.assertEqual(complete_editable('dataset'), self.NON_STRUCTURAL_AND_NAME)

    def test_labels_are_the_names_with_spaces(self):
        self.assertEqual(complete_editable_labels('dataset'),
                         [n.replace('_', ' ') for n in self.NON_STRUCTURAL_AND_NAME])

    def test_the_only_marked_exception_is_name(self):
        marked = {n for n, r in dataset_rules.RULES.items() if getattr(r, 'allowed_when_complete', False)}
        self.assertEqual(marked, {'name'})

    def test_every_other_field_conflicts_while_complete(self):
        dataset = Entity(family='default', kind='dataset', name='D')
        for name in dataset_rules.TYPES:
            if name in complete_editable('dataset'):
                continue
            with self.subTest(field=name):
                rows = evaluate(dataset, COMPLETE, {name: 'a'}, {name: 'b'}, Context(today=TODAY))
                self.assertIn('conflict', [r.impact for r in rows])

    def test_every_editable_field_does_not_conflict_while_complete(self):
        dataset = Entity(family='default', kind='dataset', name='D')
        for name in complete_editable('dataset'):
            with self.subTest(field=name):
                rows = evaluate(dataset, COMPLETE, {name: 'a'}, {name: 'b'}, Context(today=TODAY))
                self.assertNotIn('conflict', [r.impact for r in rows])
