"""The stage badge on the detail pages and the Stage column on the lists (ADR 0037 §5)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from pipes.domain.helpers.stage import set_complete, stages_for
from pipes.domain.models import EntityRelationship
from pipes.project.tests.test_project_dataset_update_view import make_dataset
from pipes.project.tests.test_project_model_run_update_view import make_model_run
from pipes.project.tests.test_project_model_update_view import make_model, make_run, valid_model_meta
from pipes.project.tests.test_project_task_update_view import make_task, valid_task_meta
from pipes.project.tests.test_project_update_view import make_entity, valid_project_meta

User = get_user_model()


class StageDisplayBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.admin = User.objects.create_superuser(
            username='root', password='pass', email='root@x.com'
        )
        self.client.force_login(self.admin)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.model = make_model(self.run)
        self.model_run = make_model_run(self.model)
        self.dataset = make_dataset(self.model_run)
        self.task = make_task(self.dataset)

    def badge(self, stage):
        return f'data-stage="{stage}"'

    def get(self, name, *args):
        return self.client.get(reverse(name, args=args))

    def model_run_page(self):
        return self.get(
            'project_model_run_detail', self.project.pk, self.model.pk, self.model_run.pk
        )

    def dataset_page(self):
        return self.get(
            'project_dataset_detail', self.project.pk, self.run.pk, self.model.pk,
            self.model_run.pk, self.dataset.pk,
        )

    def task_page(self):
        return self.get('project_task_detail', self.project.pk, self.task.pk)

    def assertBadge(self, response, stage, label):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['stage'], stage)
        self.assertEqual(response.context['stage_label'], label)
        self.assertContains(response, self.badge(stage))
        self.assertContains(response, f'>{label}</span>')


class DetailPageBadgeTest(StageDisplayBase):
    def test_project_overview(self):
        response = self.get('project_overview', self.project.pk)
        self.assertBadge(response, 'in_progress', 'In Progress')

    def test_project_overview_complete(self):
        set_complete(self.project, self.admin)
        response = self.get('project_overview', self.project.pk)
        self.assertBadge(response, 'complete', 'Complete')

    def test_project_overview_planning(self):
        lone = make_entity(meta=valid_project_meta())
        response = self.get('project_overview', lone.pk)
        self.assertBadge(response, 'planning', 'Planning')

    def test_project_run_detail(self):
        response = self.get('project_run_detail', self.project.pk, self.run.pk)
        self.assertBadge(response, 'in_progress', 'In Progress')

    def test_project_run_detail_planning(self):
        lone = make_run(self.project, meta={
            'name': 'Empty run', 'description': 'd',
            'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        response = self.get('project_run_detail', self.project.pk, lone.pk)
        self.assertBadge(response, 'planning', 'Planning')

    def test_model_detail_in_progress_then_complete_then_planning(self):
        response = self.get('project_model_detail', self.project.pk, self.model.pk)
        self.assertBadge(response, 'in_progress', 'In Progress')
        set_complete(self.model, self.admin)
        response = self.get('project_model_detail', self.project.pk, self.model.pk)
        self.assertBadge(response, 'complete', 'Complete')
        planning = make_model(self.run, valid_model_meta(name='Idle'))
        response = self.get('project_model_detail', self.project.pk, planning.pk)
        self.assertBadge(response, 'planning', 'Planning')

    def test_model_run_detail(self):
        self.assertBadge(self.model_run_page(), 'in_progress', 'In Progress')
        set_complete(self.model_run, self.admin)
        self.assertBadge(self.model_run_page(), 'complete', 'Complete')

    def test_dataset_detail(self):
        self.assertBadge(self.dataset_page(), 'in_progress', 'In Progress')
        set_complete(self.dataset, self.admin)
        self.assertBadge(self.dataset_page(), 'complete', 'Complete')

    def test_task_detail_follows_status(self):
        self.assertBadge(self.task_page(), 'planning', 'Planning')
        for status, stage, label in (
            ('RUNNING', 'in_progress', 'In Progress'),
            ('SUCCESS', 'complete', 'Complete'),
        ):
            version = self.task.current_version
            version.metadata = valid_task_meta(status=status)
            version.save()
            self.assertBadge(self.task_page(), stage, label)

    def test_team_detail_has_no_badge(self):
        team = make_entity(kind='team', meta={'name': 'Alpha', 'description': 'd', 'members': []})
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        response = self.get('project_team_detail', self.project.pk, team.pk)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-stage=')


class ListColumnTest(StageDisplayBase):
    def test_model_list_shows_stage(self):
        response = self.get('project_model_list', self.project.pk)
        self.assertContains(response, 'Stage</th>')
        self.assertContains(response, self.badge('in_progress'))

    def test_run_list_shows_stage(self):
        response = self.get('project_run_list', self.project.pk)
        self.assertContains(response, 'Stage</th>')
        self.assertContains(response, self.badge('in_progress'))

    def test_dataset_list_shows_stage(self):
        set_complete(self.dataset, self.admin)
        response = self.get('project_dataset_list', self.project.pk)
        self.assertContains(response, 'Stage</th>')
        self.assertContains(response, self.badge('complete'))

    def test_task_list_shows_stage(self):
        response = self.get('project_task_list', self.project.pk)
        self.assertContains(response, 'Stage</th>')
        self.assertContains(response, self.badge('planning'))

    def test_project_list_shows_stage(self):
        response = self.client.get(reverse('project_list'))
        self.assertContains(response, 'Stage</th>')
        self.assertContains(response, self.badge('in_progress'))

    def test_a_marked_model_shows_complete(self):
        set_complete(self.model, self.admin)
        response = self.get('project_model_list', self.project.pk)
        self.assertContains(response, self.badge('complete'))


class ListQueryCountTest(TestCase):
    """The query count of each list page does not grow with the number of rows."""

    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.admin = User.objects.create_superuser(
            username='root', password='pass', email='root@x.com'
        )
        self.client.force_login(self.admin)

    def build(self, count):
        """A project with `count` runs, each holding one model, model run, dataset and task."""
        project = make_entity(meta=valid_project_meta())
        for i in range(count):
            run = make_run(project, meta={
                'name': f'Run {i}', 'description': 'd',
                'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
            })
            model = make_model(run, valid_model_meta(name=f'Model {i}'))
            model_run = make_model_run(model)
            dataset = make_dataset(model_run)
            make_task(dataset)
        return project

    def queries(self, name, project=None):
        url = reverse(name, args=[project.pk]) if project else reverse(name)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return len(ctx)

    def assertConstant(self, name):
        small, large = self.build(2), self.build(10)
        self.queries(name, small)  # warm the caches every request shares
        few = self.queries(name, small)
        many = self.queries(name, large)
        self.assertEqual(few, many, f'{name}: {few} queries for 2 rows, {many} for 10')

    def test_model_list(self):
        self.assertConstant('project_model_list')

    def test_dataset_list(self):
        self.assertConstant('project_dataset_list')

    def test_task_list(self):
        self.assertConstant('project_task_list')

    def test_run_list(self):
        self.assertConstant('project_run_list')

    def test_project_list_derives_every_stage_in_one_call(self):
        # The page already issues per-row queries of its own (current version, latest
        # config); the stage must add none, so it is derived once for the whole page.
        for _ in range(10):
            self.build(1)
        with patch('pipes.domain.helpers.stage.stages_for', wraps=stages_for) as spy:
            response = self.client.get(reverse('project_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(len(spy.call_args.args[0]), 10)
