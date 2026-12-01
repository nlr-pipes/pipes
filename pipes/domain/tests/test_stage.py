from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from pipes.domain.helpers.stage import (
    COMPLETE,
    IN_PROGRESS,
    PLANNING,
    STAGE_LABELS,
    entity_stage,
    in_progress_descendants,
    has_stored_mark,
    reopen,
    set_complete,
    stage_change_rows,
    stage_warning_rows,
    stages_for,
)
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies.field_rules import Context, complete_editable, evaluate


def make(kind, name='E', metadata=None, complete=False):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=e, version=1, metadata=metadata or {'name': name}, is_current=True,
    )
    if complete:
        mark(e)
    return e


def mark(entity):
    entity.completed_at = timezone.now()
    entity.save(update_fields=['completed_at'])


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def make_task(status=None, complete=False):
    metadata = {'name': 'T'}
    if status is not None:
        metadata['status'] = status
    return make('task', 'T', metadata=metadata, complete=complete)


class StageConstantsTest(TestCase):
    def test_values_and_labels(self):
        self.assertEqual((PLANNING, IN_PROGRESS, COMPLETE), ('planning', 'in_progress', 'complete'))
        self.assertEqual(
            STAGE_LABELS,
            {'planning': 'Planning', 'in_progress': 'In Progress', 'complete': 'Complete'},
        )


class StoredMarkTest(TestCase):
    def test_new_entity_is_not_marked(self):
        e = make('project')
        self.assertIsNone(e.completed_at)
        self.assertIsNone(e.completed_by)

    def test_mark_records_user(self):
        user = User.objects.create_user('u', password='p')
        e = make('project')
        e.completed_at = timezone.now()
        e.completed_by = user
        e.save()
        e.refresh_from_db()
        self.assertEqual(e.completed_by, user)

    def test_deleting_user_keeps_mark(self):
        user = User.objects.create_user('u', password='p')
        e = make('project')
        e.completed_at = timezone.now()
        e.completed_by = user
        e.save()
        user.delete()
        e.refresh_from_db()
        self.assertIsNone(e.completed_by)
        self.assertIsNotNone(e.completed_at)


class ModelStageTest(TestCase):
    def test_model_without_run_is_planning(self):
        self.assertEqual(entity_stage(make('model')), PLANNING)

    def test_model_with_model_run_is_in_progress(self):
        model = make('model')
        link(model, make('model_run'), 'performs')
        self.assertEqual(entity_stage(model), IN_PROGRESS)

    def test_model_with_other_edges_only_is_planning(self):
        model = make('model')
        link(make('project_run'), model, 'requires')
        self.assertEqual(entity_stage(model), PLANNING)

    def test_marked_model_is_complete(self):
        self.assertEqual(entity_stage(make('model', complete=True)), COMPLETE)

    def test_marked_model_with_run_is_complete(self):
        model = make('model', complete=True)
        link(model, make('model_run'), 'performs')
        self.assertEqual(entity_stage(model), COMPLETE)


class ModelRunAndDatasetStageTest(TestCase):
    def test_model_run_is_never_planning(self):
        self.assertEqual(entity_stage(make('model_run')), IN_PROGRESS)

    def test_model_run_marked_is_complete(self):
        self.assertEqual(entity_stage(make('model_run', complete=True)), COMPLETE)

    def test_dataset_is_never_planning(self):
        self.assertEqual(entity_stage(make('dataset')), IN_PROGRESS)

    def test_dataset_marked_is_complete(self):
        self.assertEqual(entity_stage(make('dataset', complete=True)), COMPLETE)


class TaskStageTest(TestCase):
    def test_pending_is_planning(self):
        self.assertEqual(entity_stage(make_task('PENDING')), PLANNING)

    def test_running_is_in_progress(self):
        self.assertEqual(entity_stage(make_task('RUNNING')), IN_PROGRESS)

    def test_failure_is_in_progress(self):
        self.assertEqual(entity_stage(make_task('FAILURE')), IN_PROGRESS)

    def test_success_is_complete(self):
        self.assertEqual(entity_stage(make_task('SUCCESS')), COMPLETE)

    def test_missing_status_is_planning(self):
        self.assertEqual(entity_stage(make_task(None)), PLANNING)

    def test_unknown_status_is_planning(self):
        self.assertEqual(entity_stage(make_task('WEIRD')), PLANNING)

    def test_non_string_status_is_planning(self):
        self.assertEqual(entity_stage(make_task(5)), PLANNING)

    def test_stored_mark_is_ignored(self):
        self.assertEqual(entity_stage(make_task('PENDING', complete=True)), PLANNING)
        self.assertEqual(entity_stage(make_task('SUCCESS', complete=False)), COMPLETE)

    def test_task_without_version_is_planning(self):
        task = Entity.objects.create(family='default', kind='task', name='T')
        self.assertEqual(entity_stage(task), PLANNING)

    def test_only_current_version_counts(self):
        task = make_task('SUCCESS')
        EntityVersion.objects.filter(entity=task).update(is_current=False)
        EntityVersion.objects.create(
            entity=task, version=2, metadata={'status': 'PENDING'}, is_current=True,
        )
        self.assertEqual(entity_stage(task), PLANNING)


class ProjectRunStageTest(TestCase):
    def test_run_without_models_is_planning(self):
        self.assertEqual(entity_stage(make('project_run')), PLANNING)

    def test_run_with_planning_model_is_planning(self):
        run = make('project_run')
        link(run, make('model'), 'requires')
        self.assertEqual(entity_stage(run), PLANNING)

    def test_run_with_in_progress_model_is_in_progress(self):
        run = make('project_run')
        model = make('model')
        link(run, model, 'requires')
        link(model, make('model_run'), 'performs')
        self.assertEqual(entity_stage(run), IN_PROGRESS)

    def test_run_with_complete_model_is_in_progress(self):
        run = make('project_run')
        link(run, make('model', complete=True), 'requires')
        self.assertEqual(entity_stage(run), IN_PROGRESS)

    def test_marked_run_is_complete(self):
        self.assertEqual(entity_stage(make('project_run', complete=True)), COMPLETE)

    def test_marked_run_with_no_models_is_complete(self):
        run = make('project_run', complete=True)
        link(run, make('model'), 'requires')
        self.assertEqual(entity_stage(run), COMPLETE)


class ProjectStageTest(TestCase):
    def test_project_without_runs_is_planning(self):
        self.assertEqual(entity_stage(make('project')), PLANNING)

    def test_project_with_planning_run_is_planning(self):
        project = make('project')
        link(project, make('project_run'), 'runs')
        self.assertEqual(entity_stage(project), PLANNING)

    def test_project_with_in_progress_run_is_in_progress(self):
        project = make('project')
        run = make('project_run')
        model = make('model')
        link(project, run, 'runs')
        link(run, model, 'requires')
        link(model, make('model_run'), 'performs')
        self.assertEqual(entity_stage(project), IN_PROGRESS)

    def test_project_with_complete_run_is_in_progress(self):
        project = make('project')
        link(project, make('project_run', complete=True), 'runs')
        self.assertEqual(entity_stage(project), IN_PROGRESS)

    def test_marked_project_is_complete(self):
        self.assertEqual(entity_stage(make('project', complete=True)), COMPLETE)

    def test_team_edge_does_not_make_progress(self):
        project = make('project')
        link(project, make('team'), '_contains')
        self.assertEqual(entity_stage(project), PLANNING)


class KindsOutsideTheStageTest(TestCase):
    def test_team_has_no_stage(self):
        self.assertIsNone(entity_stage(make('team')))

    def test_catalog_kind_has_no_stage(self):
        self.assertIsNone(entity_stage(make('catalog_model')))

    def test_unknown_kind_has_no_stage(self):
        self.assertIsNone(entity_stage(make('widget')))

    def test_stages_for_omits_them(self):
        team, cat, unknown, model = make('team'), make('catalog_dataset'), make('widget'), make('model')
        result = stages_for([team, cat, unknown, model])
        self.assertEqual(result, {model.pk: PLANNING})

    def test_stages_for_empty(self):
        self.assertEqual(stages_for([]), {})


def build_graph(n_models):
    """One project with one run requiring n_models; every other model has a model run."""
    project = make('project', 'P')
    run = make('project_run', 'R')
    link(project, run, 'runs')
    entities = [project, run]
    for i in range(n_models):
        model = make('model', f'M{i}')
        link(run, model, 'requires')
        entities.append(model)
        if i % 2:
            mr = make('model_run', f'MR{i}')
            link(model, mr, 'performs')
            ds = make('dataset', f'D{i}')
            link(mr, ds, 'produced')
            task = make_task(['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'][i % 4])
            link(ds, task, 'used')
            entities += [mr, ds, task]
    return entities


class StagesForTest(TestCase):
    def test_equals_entity_stage_for_mixed_list(self):
        entities = build_graph(6)
        entities.append(make('team'))
        entities.append(make('project', 'Other', complete=True))
        entities.append(make('model', 'Done', complete=True))
        expected = {e.pk: entity_stage(e) for e in entities if entity_stage(e) is not None}
        self.assertEqual(stages_for(entities), expected)
        self.assertGreater(len(set(expected.values())), 1)

    def _count(self, n_models):
        entities = build_graph(n_models)
        # Fresh instances so no cached relations are reused.
        fresh = list(Entity.objects.filter(pk__in=[e.pk for e in entities]))
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            stages_for(fresh)
        return len(ctx.captured_queries)

    def test_query_count_is_independent_of_entity_count(self):
        small = self._count(2)
        large = self._count(10)
        self.assertEqual(small, large)
        self.assertEqual(large, 7)

    def test_models_only_bounded(self):
        models = [make('model', f'M{i}') for i in range(10)]
        with self.assertNumQueries(1):
            stages_for(models)

    def test_tasks_only_bounded(self):
        tasks = [make_task('RUNNING') for _ in range(10)]
        with self.assertNumQueries(1):
            stages_for(tasks)


class InProgressDescendantsTest(TestCase):
    def test_lists_only_in_progress(self):
        project = make('project')
        run = make('project_run')
        planning_model = make('model', 'planning')
        active_model = make('model', 'active')
        mr = make('model_run')
        ds = make('dataset')
        done_ds = make('dataset', 'done', complete=True)
        running = make_task('RUNNING')
        pending = make_task('PENDING')
        link(project, run, 'runs')
        link(run, planning_model, 'requires')
        link(run, active_model, 'requires')
        link(active_model, mr, 'performs')
        link(mr, ds, 'produced')
        link(mr, done_ds, 'produced')
        link(ds, running, 'used')
        link(ds, pending, 'used')
        link(project, make('team'), '_contains')
        peer = make('model', 'peer')
        make_performing = make('model_run', 'peer run')
        link(peer, make_performing, 'performs')
        link(active_model, peer, 'handoff')
        link(active_model, make('team', 'affiliated team'), 'affiliated')
        result = in_progress_descendants(project)
        self.assertEqual(
            {e.pk for e in result}, {run.pk, active_model.pk, mr.pk, ds.pk, running.pk},
        )

    def test_leaf_has_none(self):
        self.assertEqual(in_progress_descendants(make('model')), [])


class MigrationDefaultTest(TestCase):
    def test_a_new_entity_defaults_to_no_mark(self):
        Entity.objects.bulk_create(
            [Entity(family='default', kind='project', name=f'P{i}') for i in range(3)]
        )
        self.assertFalse(Entity.objects.exclude(completed_at__isnull=True).exists())
        self.assertFalse(Entity.objects.exclude(completed_by__isnull=True).exists())

    def test_migration_adds_nullable_columns(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cols = {
                c.name: c.null_ok
                for c in connection.introspection.get_table_description(cursor, 'pipes_domain_entities')
            }
        self.assertTrue(cols['completed_at'])
        self.assertTrue(cols['completed_by_id'])


def lock_rows(entity, changes, stage=None):
    """The field-rules rows of `changes` laid over the stored metadata, at `stage` (derived when not given)."""
    current = entity.current_version.metadata
    if stage is None:
        stage = entity_stage(entity)
    return evaluate(entity, stage, current, {**current, **changes}, Context(entity=entity))


class CompleteEditableTest(TestCase):
    def test_editable_fields_per_kind_follow_the_field_types(self):
        self.assertEqual(complete_editable('project'), ['description', 'name', 'owner', 'title'])
        self.assertEqual(complete_editable('project_run'), ['description', 'name'])
        self.assertEqual(
            complete_editable('model'),
            ['description', 'display_name', 'modeling_team', 'name', 'other', 'type'],
        )
        self.assertEqual(complete_editable('model_run'), ['description', 'notes'])
        self.assertIn('description', complete_editable('dataset'))
        self.assertIn('display_name', complete_editable('dataset'))
        self.assertEqual(
            complete_editable('task'), ['description', 'label', 'logs', 'name', 'notes', 'status'],
        )

    def test_the_allowlist_constants_are_gone(self):
        from pipes.domain.helpers import stage
        self.assertFalse(hasattr(stage, 'COMPLETE_EDITABLE'))
        self.assertFalse(hasattr(stage, 'complete_lock_rows'))

    def test_names_only_schema_fields(self):
        from pipes.domain.helpers.entity_update import VALIDATOR_MAP
        for kind in VALIDATOR_MAP:
            if kind == 'team':
                continue
            fields = set(VALIDATOR_MAP[kind].SCHEMA_CLASS.model_fields)
            self.assertLessEqual(set(complete_editable(kind)), fields, kind)


class CompleteLockRowsTest(TestCase):
    """The Complete lock of ADR 0037, now decided by the field rules (ADR 0038 §3)."""

    def test_planning_entity_has_no_conflict(self):
        model = make('model')
        rows = lock_rows(model, {'scheduled_end': '2027-01-01'})
        self.assertEqual([r.impact for r in rows], ['info'])

    def test_in_progress_entity_has_no_conflict(self):
        model = make('model')
        link(model, make('model_run', 'MR'), 'performs')
        rows = lock_rows(model, {'scheduled_end': '2027-01-01'})
        # The date rule: extending the range is an `info` row, never a conflict.
        self.assertEqual([r.impact for r in rows], ['info'])

    def test_complete_entity_conflicts_on_a_field_that_is_not_non_structural(self):
        model = make('model', 'M', complete=True)
        rows = lock_rows(model, {'scheduled_end': '2027-01-01'})
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.impact, 'conflict')
        self.assertEqual(row.direction, 'upstream')
        self.assertEqual(row.entity_id, model.pk)
        self.assertEqual(row.entity_name, 'M')
        self.assertEqual(row.kind, 'model')
        self.assertEqual(row.field, 'scheduled_end')
        self.assertIn('scheduled_end', row.message)
        self.assertIn('cannot change while the Model is Complete. Reopen it first.', row.message)

    def test_message_uses_the_kind_label_of_a_multiword_kind(self):
        run = make('project_run', 'R', complete=True)
        rows = lock_rows(run, {'scheduled_end': 'x'})
        self.assertIn('while the Project Run is Complete', rows[0].message)

    def test_non_structural_fields_do_not_conflict(self):
        model = make('model', complete=True)
        rows = lock_rows(model, {'description': 'd', 'display_name': 'n'})
        self.assertEqual(rows, [])

    def test_a_project_title_is_editable_while_complete(self):
        project = make('project', complete=True)
        self.assertEqual(lock_rows(project, {'title': 'New title'}), [])

    def test_project_scenarios_and_scheduled_end_conflict_while_complete(self):
        project = make('project', complete=True)
        rows = lock_rows(project, {'scenarios': [{'name': 'S'}], 'scheduled_end': '2030-01-01'})
        self.assertEqual({(r.field, r.impact) for r in rows},
                         {('scenarios', 'conflict'), ('scheduled_end', 'conflict')})

    def test_project_name_and_owner_are_allowed_while_complete(self):
        project = make('project', complete=True)
        rows = lock_rows(project, {'name': 'Renamed', 'owner': {'email': 'n@x.com'}})
        self.assertEqual({(r.field, r.impact) for r in rows}, {('name', 'info'), ('owner', 'info')})

    def test_a_task_name_is_editable_while_complete(self):
        task = make_task('SUCCESS')
        self.assertEqual(lock_rows(task, {'name': 'Renamed task'}), [])

    def test_one_row_per_locked_field(self):
        model = make('model', complete=True)
        rows = lock_rows(model, {'description': 'd', 'scheduled_end': 'x', 'scheduled_start': 'y'})
        self.assertEqual({r.field for r in rows}, {'scheduled_end', 'scheduled_start'})

    def test_no_changes_is_a_stage_only_change_and_allowed(self):
        model = make('model', complete=True)
        self.assertEqual(lock_rows(model, {}), [])

    def test_a_field_outside_the_schema_counts_as_structural_and_is_locked(self):
        project = make('project', complete=True)
        rows = lock_rows(project, {'notes': 'n'})
        self.assertEqual([(r.field, r.impact) for r in rows], [('notes', 'conflict')])

    def test_task_success_is_locked(self):
        task = make_task('SUCCESS')
        rows = lock_rows(task, {'input_datasets': ['a']})
        self.assertEqual([r.field for r in rows], ['input_datasets'])
        self.assertIn('while the Task is Complete', rows[0].message)

    def test_task_success_status_alone_reopens(self):
        task = make_task('SUCCESS')
        rows = lock_rows(task, {'status': 'FAILURE'})
        self.assertEqual([(r.field, r.impact) for r in rows], [('status', 'warning')])

    def test_task_success_status_with_another_field_blocks_the_other(self):
        task = make_task('SUCCESS')
        rows = lock_rows(task, {'status': 'PENDING', 'input_datasets': ['a']})
        self.assertEqual(
            {(r.field, r.impact) for r in rows},
            {('status', 'warning'), ('input_datasets', 'conflict')},
        )

    def test_task_not_success_is_not_locked(self):
        task = make_task('RUNNING')
        rows = lock_rows(task, {'input_datasets': ['a']})
        self.assertNotIn('conflict', {r.impact for r in rows})

    def test_kind_without_a_stage_is_not_locked(self):
        team = make('team', complete=True)
        self.assertEqual(lock_rows(team, {'name': 'x'}), [])

    @staticmethod
    def _family():
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def test_plan_update_with_an_explicit_stage_skips_the_lookup(self):
        from unittest import mock
        from pipes.domain.helpers.entity_update import plan_update
        self._family()
        model = make('model', metadata={'name': 'E', 'scheduled_end': 'x'})
        with mock.patch('pipes.domain.helpers.entity_update.entity_stage') as derive:
            plan_update(model, {'name': 'E', 'scheduled_end': 'y'}, stage=COMPLETE)
        derive.assert_not_called()

    def test_plan_update_derives_the_stage_when_none_is_given(self):
        from unittest import mock
        from pipes.domain.helpers.entity_update import plan_update
        self._family()
        model = make('model')
        with mock.patch(
            'pipes.domain.helpers.entity_update.entity_stage', return_value=COMPLETE,
        ) as derive:
            plan_update(model, {'name': 'E', 'scheduled_end': 'y'})
        derive.assert_called_once()


class InProgressDescendantsHierarchyOnlyTest(TestCase):
    def test_handoff_peer_and_its_subtree_are_not_descendants(self):
        run = make('project_run')
        model = make('model', 'm')
        peer = make('model', 'peer')
        peer_run = make('model_run', 'peer run')
        link(run, model, 'requires')
        link(run, peer, 'requires')
        link(peer, peer_run, 'performs')
        link(model, peer, 'handoff')
        mine = make('model_run', 'mine')
        link(model, mine, 'performs')
        self.assertEqual([e.pk for e in in_progress_descendants(model)], [mine.pk])

    def test_a_peer_reached_only_by_handoff_is_not_listed(self):
        model = make('model', 'm')
        peer = make('model', 'peer')
        link(peer, make('model_run', 'r'), 'performs')
        link(model, peer, 'handoff')
        self.assertEqual(in_progress_descendants(model), [])


class ProgressEdgeKindTest(TestCase):
    def test_run_edge_to_a_non_model_is_not_progress(self):
        run = make('project_run')
        link(run, make('team', complete=True), 'requires')
        self.assertEqual(entity_stage(run), PLANNING)

    def test_project_edge_to_a_non_run_is_not_progress(self):
        project = make('project')
        link(project, make('team', complete=True), 'runs')
        self.assertEqual(entity_stage(project), PLANNING)


class StoredMarkHelpersTest(TestCase):
    def test_has_stored_mark_by_kind(self):
        for kind in ('project', 'project_run', 'model', 'model_run', 'dataset'):
            self.assertTrue(has_stored_mark(make(kind)), kind)
        for kind in ('task', 'team', 'catalog_model'):
            self.assertFalse(has_stored_mark(make(kind)), kind)

    def test_set_complete_records_time_and_user(self):
        user = User.objects.create_user('u', password='p')
        model = make('model')
        set_complete(model, user)
        model.refresh_from_db()
        self.assertIsNotNone(model.completed_at)
        self.assertEqual(model.completed_by, user)
        self.assertEqual(entity_stage(model), COMPLETE)

    def test_set_complete_twice_keeps_the_first_mark(self):
        first, second = User.objects.create_user('a', password='p'), User.objects.create_user('b', password='p')
        model = make('model')
        set_complete(model, first)
        stamp = model.completed_at
        set_complete(model, second)
        model.refresh_from_db()
        self.assertEqual(model.completed_by, first)
        self.assertEqual(model.completed_at, stamp)

    def test_set_complete_without_a_user(self):
        model = make('model')
        set_complete(model, None)
        model.refresh_from_db()
        self.assertIsNotNone(model.completed_at)
        self.assertIsNone(model.completed_by)

    def test_reopen_clears_the_mark(self):
        user = User.objects.create_user('u', password='p')
        model = make('model')
        set_complete(model, user)
        reopen(model)
        model.refresh_from_db()
        self.assertIsNone(model.completed_at)
        self.assertIsNone(model.completed_by)
        self.assertEqual(entity_stage(model), PLANNING)

    def test_reopen_of_an_unmarked_entity_is_a_no_op(self):
        model = make('model')
        reopen(model)
        self.assertIsNone(model.completed_at)

    def test_a_kind_without_a_stored_mark_raises(self):
        for kind in ('task', 'team'):
            entity = make(kind)
            with self.assertRaises(ValueError):
                set_complete(entity, None)
            with self.assertRaises(ValueError):
                reopen(entity)


class StageChangeRowsTest(TestCase):
    def test_marking_shows_from_and_to_labels(self):
        model = make('model')
        link(model, make('model_run'), 'performs')
        self.assertEqual(
            stage_change_rows(model, True),
            [{'field': 'Stage', 'from': 'In Progress', 'to': 'Complete'}],
        )

    def test_marking_from_planning(self):
        self.assertEqual(
            stage_change_rows(make('model'), True),
            [{'field': 'Stage', 'from': 'Planning', 'to': 'Complete'}],
        )

    def test_reopen_shows_the_derived_stage(self):
        model = make('model', complete=True)
        self.assertEqual(
            stage_change_rows(model, False),
            [{'field': 'Stage', 'from': 'Complete', 'to': 'Planning'}],
        )
        link(model, make('model_run'), 'performs')
        self.assertEqual(
            stage_change_rows(model, False),
            [{'field': 'Stage', 'from': 'Complete', 'to': 'In Progress'}],
        )

    def test_no_change_gives_no_rows(self):
        self.assertEqual(stage_change_rows(make('model'), None), [])
        self.assertEqual(stage_change_rows(make('model'), False), [])
        self.assertEqual(stage_change_rows(make('model', complete=True), True), [])

    def test_a_kind_without_a_stored_mark_gives_no_rows(self):
        self.assertEqual(stage_change_rows(make_task('PENDING'), True), [])

    def test_reopen_does_not_mutate_the_entity(self):
        model = make('model', complete=True)
        stage_change_rows(model, False)
        self.assertIsNotNone(model.completed_at)


class StageWarningRowsTest(TestCase):
    def test_marking_warns_for_each_in_progress_descendant(self):
        model = make('model', 'm')
        run = make('model_run', 'mr')
        task = make_task('RUNNING')
        ds = make('dataset', 'ds')
        link(model, run, 'performs')
        link(run, ds, 'produced')
        link(ds, task, 'used')
        rows = stage_warning_rows(model, True)
        self.assertEqual({r.entity_id for r in rows}, {run.pk, ds.pk, task.pk})
        for row in rows:
            self.assertEqual((row.impact, row.direction), ('warning', 'downstream'))
            self.assertIn('In Progress', row.message)
            self.assertIn(row.entity_name, row.message)

    def test_reopen_and_no_change_give_no_warnings(self):
        model = make('model', 'm', complete=True)
        link(model, make('model_run'), 'performs')
        self.assertEqual(stage_warning_rows(model, False), [])
        self.assertEqual(stage_warning_rows(model, None), [])
        self.assertEqual(stage_warning_rows(model, True), [])

    def test_complete_and_planning_descendants_do_not_warn(self):
        model = make('model', 'm')
        run = make('model_run', 'mr', complete=True)
        link(model, run, 'performs')
        self.assertEqual(stage_warning_rows(model, True), [])
