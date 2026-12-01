"""Stage-aware update policies (ADR 0037 §4): every rule is a warning that fires only
while the changed entity is In Progress and only when the field it watches changed."""
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies.DatasetUpdatePolicy import DatasetUpdatePolicy
from pipes.family.contrib.default.policies.ModelRunUpdatePolicy import ModelRunUpdatePolicy
from pipes.family.contrib.default.policies.ModelUpdatePolicy import ModelUpdatePolicy
from pipes.family.contrib.default.policies.TaskUpdatePolicy import TaskUpdatePolicy
from pipes.family.models import Family

PLANNING, IN_PROGRESS, COMPLETE = 'planning', 'in_progress', 'complete'


def make(kind, name, **metadata):
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    return entity


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def merged(entity, **changes):
    return {**entity.current_version.metadata, **changes}


def meta(entity):
    return entity.current_version.metadata


def set_meta(entity, **changes):
    version = entity.current_version
    version.metadata = {**version.metadata, **changes}
    version.save()


def with_stage(policy_cls, stage):
    policy = policy_cls()
    policy.stage = stage
    return policy


class ModelRenameTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R', topology=[
            {'from_model': 'Old', 'to_model': 'Other', 'handoffs': []},
            {'from_model': 'Third', 'to_model': 'Fourth', 'handoffs': []},
        ])
        self.other_run = make('project_run', 'R2', topology=[
            {'from_model': 'Third', 'to_model': 'Fourth', 'handoffs': []},
        ])
        self.model = make('model', 'Old', description='d')
        link(self.run, self.model, 'requires')

    def rows(self, stage, parent=None, **changes):
        policy = with_stage(ModelUpdatePolicy, stage)
        return policy.check_as_downstream(
            self.model, meta(self.model), parent or self.run, merged(self.model, **changes),
        )

    def test_rename_warns_the_run_naming_the_old_model(self):
        (row,) = self.rows(IN_PROGRESS, name='New')
        self.assertEqual(row.entity_id, self.run.pk)
        self.assertEqual(row.kind, 'project_run')
        self.assertEqual(row.direction, 'upstream')
        self.assertEqual(row.field, 'topology')
        self.assertEqual(row.current_value, 'Old')
        self.assertEqual(row.impact, 'warning')
        self.assertEqual(
            row.message,
            "Project run 'R' names this model in its topology ('Old'); "
            "renaming the model leaves that entry unmatched.",
        )

    def test_to_model_entries_are_found_too(self):
        run = make('project_run', 'R3', topology=[{'from_model': 'X', 'to_model': 'Old', 'handoffs': []}])
        self.assertEqual(len(self.rows(IN_PROGRESS, parent=run, name='New')), 1)

    def test_run_that_does_not_name_the_model_is_not_warned(self):
        self.assertEqual(self.rows(IN_PROGRESS, parent=self.other_run, name='New'), [])

    def test_parent_of_another_kind_is_not_warned(self):
        project = make('project', 'P', topology=[{'from_model': 'Old', 'to_model': 'Z'}])
        self.assertEqual(self.rows(IN_PROGRESS, parent=project, name='New'), [])

    def test_only_in_progress(self):
        self.assertEqual(self.rows(PLANNING, name='New'), [])
        self.assertEqual(self.rows(COMPLETE, name='New'), [])

    def test_only_when_the_name_changed(self):
        self.assertEqual(self.rows(IN_PROGRESS, description='other'), [])
        self.assertEqual(self.rows(IN_PROGRESS, name='Old'), [])

    def test_run_without_a_topology_is_not_warned(self):
        bare = make('project_run', 'Bare')
        self.assertEqual(self.rows(IN_PROGRESS, parent=bare, name='New'), [])


class DatasetRenameTest(TestCase):
    """A dataset rename warns every task of the same model run that lists the old name,
    whichever of the run's datasets the task is attached below."""

    def setUp(self):
        self.model_run = make('model_run', 'MR')
        self.dataset = make('dataset', 'Old')
        self.sibling = make('dataset', 'Sibling')
        link(self.model_run, self.dataset, 'produced')
        link(self.model_run, self.sibling, 'produced')
        self.reads = make('task', 'Reader', input_datasets=['Old'], output_datasets=[])
        self.writes = make('task', 'Writer', input_datasets=[], output_datasets=['Old', 'Keep'])
        self.both = make('task', 'Both', input_datasets=['Old'], output_datasets=['Old'])
        self.unrelated = make('task', 'Unrelated', input_datasets=['Keep'], output_datasets=[])
        for task in (self.reads, self.writes, self.both, self.unrelated):
            link(self.dataset, task, 'used')

    def rows(self, stage, parent=None, **changes):
        policy = with_stage(DatasetUpdatePolicy, stage)
        return policy.check_as_downstream(
            self.dataset, meta(self.dataset), parent or self.model_run,
            merged(self.dataset, **changes),
        )

    def by_task(self, rows):
        return {row.entity_name: row for row in rows}

    def test_rename_warns_a_task_listing_the_old_name(self):
        row = self.by_task(self.rows(IN_PROGRESS, name='New'))['Reader']
        self.assertEqual(row.entity_id, self.reads.pk)
        self.assertEqual(row.kind, 'task')
        self.assertEqual(row.direction, 'downstream')
        self.assertEqual(row.field, 'input_datasets')
        self.assertEqual(row.current_value, 'Old')
        self.assertEqual(row.impact, 'warning')
        self.assertEqual(
            row.message,
            "Task 'Reader' lists this dataset ('Old') in input_datasets; "
            "renaming the dataset leaves that entry unmatched.",
        )

    def test_output_list(self):
        row = self.by_task(self.rows(IN_PROGRESS, name='New'))['Writer']
        self.assertEqual(row.field, 'output_datasets')
        self.assertIn('in output_datasets', row.message)

    def test_task_listing_it_twice_is_one_row_naming_both_lists(self):
        rows = [r for r in self.rows(IN_PROGRESS, name='New') if r.entity_name == 'Both']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].field, 'input_datasets')
        self.assertIn('in input_datasets and output_datasets', rows[0].message)

    def test_unrelated_task_is_not_warned(self):
        self.assertNotIn('Unrelated', self.by_task(self.rows(IN_PROGRESS, name='New')))

    def test_task_below_a_sibling_dataset_is_warned(self):
        elsewhere = make('task', 'Elsewhere', input_datasets=['Old'], output_datasets=[])
        link(self.sibling, elsewhere, 'used')
        self.assertIn('Elsewhere', self.by_task(self.rows(IN_PROGRESS, name='New')))

    def test_task_of_another_model_run_is_not_warned(self):
        other_run = make('model_run', 'MR2')
        other_dataset = make('dataset', 'Other')
        link(other_run, other_dataset, 'produced')
        foreign = make('task', 'Foreign', input_datasets=['Old'], output_datasets=[])
        link(other_dataset, foreign, 'used')
        self.assertNotIn('Foreign', self.by_task(self.rows(IN_PROGRESS, name='New')))

    def test_a_task_below_two_datasets_of_the_run_is_one_row(self):
        link(self.sibling, self.reads, 'used')
        rows = [r for r in self.rows(IN_PROGRESS, name='New') if r.entity_name == 'Reader']
        self.assertEqual(len(rows), 1)

    def test_a_pending_task_is_still_warned_by_name(self):
        pending = make('task', 'Pending', status='PENDING', input_datasets=['Old'], output_datasets=[])
        link(self.sibling, pending, 'used')
        self.assertIn('Pending', self.by_task(self.rows(IN_PROGRESS, name='New')))

    def test_string_valued_lists_do_not_match_as_a_substring(self):
        stringy = make('task', 'Stringy', input_datasets='Old and more', output_datasets={'Old': 1})
        link(self.dataset, stringy, 'used')
        self.assertNotIn('Stringy', self.by_task(self.rows(IN_PROGRESS, name='New')))

    def test_only_in_progress(self):
        self.assertEqual(self.rows(PLANNING, name='New'), [])
        self.assertEqual(self.rows(COMPLETE, name='New'), [])

    def test_only_when_the_name_changed(self):
        self.assertEqual(self.rows(IN_PROGRESS, description='x'), [])
        self.assertEqual(self.rows(IN_PROGRESS, name='Old'), [])

    def test_only_the_model_run_ancestor_is_checked(self):
        project_run = make('project_run', 'R')
        self.assertEqual(self.rows(IN_PROGRESS, parent=project_run, name='New'), [])

    def test_the_downstream_side_has_no_rows_of_its_own(self):
        policy = with_stage(DatasetUpdatePolicy, IN_PROGRESS)
        self.assertEqual(
            policy.check_as_upstream(self.dataset, merged(self.dataset, name='New'), self.reads, meta(self.reads)),
            [],
        )

    def test_query_count_is_bounded(self):
        for index in range(5):
            extra = make('dataset', f'X{index}')
            link(self.model_run, extra, 'produced')
            link(extra, make('task', f'XT{index}', input_datasets=['Old']), 'used')
        policy = with_stage(DatasetUpdatePolicy, IN_PROGRESS)
        current = meta(self.dataset)
        proposed = {**current, 'name': 'New'}
        with self.assertNumQueries(1):
            policy.check_as_downstream(self.dataset, current, self.model_run, proposed)
        with self.assertNumQueries(0):
            policy.check_as_downstream(self.dataset, current, self.model_run, {**current, 'description': 'x'})


class TaskDatasetListTest(TestCase):
    def setUp(self):
        self.model_run = make('model_run', 'MR')
        self.other_run = make('model_run', 'MR2')
        self.d1 = make('dataset', 'D1')
        self.d2 = make('dataset', 'D2')
        self.elsewhere = make('dataset', 'Elsewhere')
        link(self.model_run, self.d1, 'produced')
        link(self.model_run, self.d2, 'produced')
        link(self.other_run, self.elsewhere, 'produced')
        self.task = make('task', 'T', input_datasets=['D1'], output_datasets=[])
        link(self.d1, self.task, 'used')

    def rows(self, stage, parent=None, **changes):
        policy = with_stage(TaskUpdatePolicy, stage)
        current = meta(self.task)
        return policy.check_as_downstream(
            self.task, current, parent or self.model_run, {**current, **changes},
        )

    def test_unknown_new_name_warns(self):
        (row,) = self.rows(IN_PROGRESS, input_datasets=['D1', 'Missing'])
        self.assertEqual(row.entity_id, self.task.pk)
        self.assertEqual(row.kind, 'task')
        self.assertEqual(row.direction, 'upstream')
        self.assertEqual(row.field, 'input_datasets')
        self.assertEqual(row.current_value, 'Missing')
        self.assertEqual(row.impact, 'warning')
        self.assertEqual(
            row.message,
            "Dataset 'Missing' in input_datasets is not a dataset of model run 'MR'.",
        )

    def test_output_list_is_checked_too(self):
        (row,) = self.rows(IN_PROGRESS, output_datasets=['Missing'])
        self.assertEqual(row.field, 'output_datasets')

    def test_known_names_and_names_of_the_model_run_do_not_warn(self):
        self.assertEqual(self.rows(IN_PROGRESS, input_datasets=['D1', 'D2'], output_datasets=['D2']), [])

    def test_name_of_another_model_runs_dataset_warns(self):
        (row,) = self.rows(IN_PROGRESS, output_datasets=['Elsewhere'])
        self.assertEqual(row.current_value, 'Elsewhere')

    def test_only_newly_listed_names_are_checked(self):
        # 'Stale' was already listed before the edit, so a re-save of the list adds no row.
        set_meta(self.task, input_datasets=['D1', 'Stale'])
        self.assertEqual(self.rows(IN_PROGRESS, input_datasets=['D1', 'Stale']), [])
        self.assertEqual(self.rows(IN_PROGRESS, input_datasets=['Stale']), [])

    def test_only_when_a_list_changed(self):
        set_meta(self.task, output_datasets=['Stale'])
        self.assertEqual(self.rows(IN_PROGRESS, notes='x'), [])

    def test_only_in_progress(self):
        self.assertEqual(self.rows(PLANNING, input_datasets=['Missing']), [])
        self.assertEqual(self.rows(COMPLETE, input_datasets=['Missing']), [])

    def test_one_row_per_new_name(self):
        rows = self.rows(IN_PROGRESS, input_datasets=['D1', 'A', 'B'])
        self.assertEqual([r.current_value for r in rows], ['A', 'B'])

    def test_only_the_model_run_ancestor_is_checked(self):
        dataset = make('dataset', 'D1')
        self.assertEqual(self.rows(IN_PROGRESS, parent=dataset, input_datasets=['Missing']), [])

    def test_query_count_is_bounded(self):
        for index in range(5):
            extra = make('dataset', f'X{index}')
            link(self.model_run, extra, 'produced')
        policy = with_stage(TaskUpdatePolicy, IN_PROGRESS)
        current = meta(self.task)
        proposed = {**current, 'input_datasets': ['D1', 'Missing']}
        with self.assertNumQueries(1):
            policy.check_as_downstream(self.task, current, self.model_run, proposed)
        with self.assertNumQueries(0):
            policy.check_as_downstream(self.task, current, self.model_run, {**current, 'notes': 'x'})


class ModelRunPolicyTest(TestCase):
    def test_a_model_run_has_no_rules(self):
        run = make('model_run', 'MR')
        child = make('dataset', 'D')
        parent = make('model', 'M')
        policy = with_stage(ModelRunUpdatePolicy, IN_PROGRESS)
        self.assertEqual(policy.check_as_upstream(run, merged(run, name='New'), child, meta(child)), [])
        self.assertEqual(policy.check_as_downstream(run, meta(run), parent, merged(run, name='New')), [])


class AnalyzerIntegrationTest(TestCase):
    """The analyzer hands the derived stage to each rule."""

    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.run = make('project_run', 'R', topology=[{'from_model': 'Old', 'to_model': 'Z', 'handoffs': []}])
        self.model = make('model', 'Old', description='d')
        link(self.run, self.model, 'requires')

    def test_planning_model_rename_has_no_rows(self):
        plan = ImpactAnalyzer(self.model, {'name': 'New'}).analyze()
        self.assertEqual(plan.impacts, [])

    def test_in_progress_model_rename_warns_the_run(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        plan = ImpactAnalyzer(self.model, {'name': 'New'}).analyze()
        self.assertEqual([(r.entity_id, r.field, r.impact) for r in plan.impacts],
                         [(self.run.pk, 'topology', 'warning')])
        self.assertTrue(plan.can_apply)

    def test_in_progress_unrelated_edit_has_no_rows(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        plan = ImpactAnalyzer(self.model, {'description': 'other'}).analyze()
        self.assertEqual(plan.impacts, [])

    def test_task_list_through_the_analyzer(self):
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'D1')
        task = make('task', 'T', status='RUNNING', input_datasets=[], output_datasets=[])
        link(model_run, dataset, 'produced')
        link(dataset, task, 'used')
        plan = ImpactAnalyzer(task, {'input_datasets': ['D1', 'Missing']}).analyze()
        self.assertEqual([(r.entity_id, r.current_value) for r in plan.impacts], [(task.pk, 'Missing')])

    def test_dataset_rename_through_the_analyzer(self):
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'Old')
        sibling = make('dataset', 'Sibling')
        link(model_run, dataset, 'produced')
        link(model_run, sibling, 'produced')
        below = make('task', 'Below', status='RUNNING', input_datasets=['Old'], output_datasets=[])
        beside = make('task', 'Beside', status='RUNNING', input_datasets=[], output_datasets=['Old'])
        pending = make('task', 'Pending', status='PENDING', input_datasets=['Old'], output_datasets=[])
        unrelated = make('task', 'Unrelated', status='RUNNING', input_datasets=['Keep'], output_datasets=[])
        link(dataset, below, 'used')
        link(sibling, beside, 'used')
        link(sibling, pending, 'used')
        link(sibling, unrelated, 'used')
        other_run = make('model_run', 'MR2')
        other_dataset = make('dataset', 'Other')
        link(other_run, other_dataset, 'produced')
        foreign = make('task', 'Foreign', status='RUNNING', input_datasets=['Old'], output_datasets=[])
        link(other_dataset, foreign, 'used')

        plan = ImpactAnalyzer(dataset, {'name': 'New'}).analyze()

        names = sorted(r.entity_name for r in plan.impacts)
        self.assertEqual(names, ['Below', 'Beside', 'Pending'])
        self.assertTrue(all(r.impact == 'warning' and r.direction == 'downstream' for r in plan.impacts))
        self.assertTrue(plan.can_apply)

    def test_dataset_rename_in_complete_or_injected_planning_stage_warns_nothing(self):
        # A rename warns only while the dataset is In Progress: a Complete stage and an
        # injected Planning stage (a dataset is never Planning itself) raise no warnings.
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'Old')
        link(model_run, dataset, 'produced')
        task = make('task', 'T', status='RUNNING', input_datasets=['Old'], output_datasets=[])
        link(dataset, task, 'used')
        plan = ImpactAnalyzer(dataset, {'name': 'New'}, stage=COMPLETE).analyze()
        self.assertEqual(plan.impacts, [])
        plan = ImpactAnalyzer(dataset, {'name': 'New'}, stage=PLANNING).analyze()
        self.assertEqual(plan.impacts, [])

    def test_dataset_rename_query_count_does_not_grow_with_the_tasks(self):
        def build(count):
            model_run = make('model_run', f'MR{count}')
            dataset = make('dataset', f'Old{count}')
            link(model_run, dataset, 'produced')
            for index in range(count):
                side = make('dataset', f'S{count}-{index}')
                link(model_run, side, 'produced')
                task = make('task', f'T{count}-{index}', status='RUNNING',
                            input_datasets=[f'Old{count}'], output_datasets=[])
                link(side, task, 'used')
            return dataset

        small, large = build(1), build(6)
        analyzer = ImpactAnalyzer(small, {'name': 'New'})
        with CaptureQueriesContext(connection) as small_ctx:
            analyzer.analyze()
        analyzer = ImpactAnalyzer(large, {'name': 'New'})
        with CaptureQueriesContext(connection) as large_ctx:
            plan = analyzer.analyze()
        self.assertEqual(len(plan.impacts), 6)
        self.assertEqual(len(small_ctx), len(large_ctx))

    def test_pending_task_list_edit_has_no_rows_through_the_analyzer(self):
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'D1')
        task = make('task', 'T', status='PENDING', input_datasets=[], output_datasets=[])
        link(model_run, dataset, 'produced')
        link(dataset, task, 'used')
        plan = ImpactAnalyzer(task, {'input_datasets': ['D1', 'Missing']}).analyze()
        self.assertEqual(plan.impacts, [])
