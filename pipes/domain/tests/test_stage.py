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
    stages_for,
)
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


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
        result = in_progress_descendants(project)
        self.assertEqual(
            {e.pk for e in result}, {run.pk, active_model.pk, mr.pk, ds.pk, running.pk},
        )

    def test_leaf_has_none(self):
        self.assertEqual(in_progress_descendants(make('model')), [])


class MigrationDefaultTest(TestCase):
    def test_existing_style_rows_have_null_mark(self):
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
