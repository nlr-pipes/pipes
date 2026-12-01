"""Stage-aware update policies (ADR 0037 §4): every rule is a warning that fires only
while the changed entity is In Progress and only when the field it watches changed."""
from django.test import TestCase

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
    def setUp(self):
        self.dataset = make('dataset', 'Old')
        self.reads = make('task', 'Reader', input_datasets=['Old'], output_datasets=[])
        self.writes = make('task', 'Writer', input_datasets=[], output_datasets=['Old', 'Keep'])
        self.both = make('task', 'Both', input_datasets=['Old'], output_datasets=['Old'])
        self.unrelated = make('task', 'Unrelated', input_datasets=['Keep'], output_datasets=[])
        for task in (self.reads, self.writes, self.both, self.unrelated):
            link(self.dataset, task, 'used')

    def rows(self, stage, task, **changes):
        policy = with_stage(DatasetUpdatePolicy, stage)
        return policy.check_as_upstream(self.dataset, merged(self.dataset, **changes), task, meta(task))

    def test_rename_warns_a_task_listing_the_old_name(self):
        (row,) = self.rows(IN_PROGRESS, self.reads, name='New')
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
        (row,) = self.rows(IN_PROGRESS, self.writes, name='New')
        self.assertEqual(row.field, 'output_datasets')
        self.assertIn('in output_datasets', row.message)

    def test_task_listing_it_twice_is_one_row_naming_both_lists(self):
        (row,) = self.rows(IN_PROGRESS, self.both, name='New')
        self.assertEqual(row.field, 'input_datasets')
        self.assertIn('in input_datasets and output_datasets', row.message)

    def test_unrelated_task_is_not_warned(self):
        self.assertEqual(self.rows(IN_PROGRESS, self.unrelated, name='New'), [])

    def test_only_in_progress(self):
        self.assertEqual(self.rows(PLANNING, self.reads, name='New'), [])
        self.assertEqual(self.rows(COMPLETE, self.reads, name='New'), [])

    def test_only_when_the_name_changed(self):
        self.assertEqual(self.rows(IN_PROGRESS, self.reads, description='x'), [])
        self.assertEqual(self.rows(IN_PROGRESS, self.reads, name='Old'), [])

    def test_a_child_that_is_not_a_task_is_ignored(self):
        other = make('dataset', 'D2', input_datasets=['Old'])
        policy = with_stage(DatasetUpdatePolicy, IN_PROGRESS)
        self.assertEqual(
            policy.check_as_upstream(self.dataset, merged(self.dataset, name='New'), other, meta(other)),
            [],
        )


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
