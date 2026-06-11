from datetime import date

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_project(user=None, start='2024-01-01', end='2024-12-31', milestones=None):
    e = Entity.objects.create(family='default', kind='project', name='TestProject', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'TestProject',
            'description': '',
            'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': start,
            'scheduled_end': end,
            'milestones': milestones or [],
        },
    )
    return e


def make_run(name, project, start='2024-02-01', end='2024-06-30'):
    e = Entity.objects.create(family='default', kind='project_run', name=name)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': '',
            'scheduled_start': start, 'scheduled_end': end,
        },
    )
    EntityRelationship.objects.create(source=project, target=e, label='runs')
    return e


def make_model(name, run, start='2024-03-01', end='2024-05-31'):
    e = Entity.objects.create(family='default', kind='model', name=name)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': '',
            'scheduled_start': start, 'scheduled_end': end,
        },
    )
    EntityRelationship.objects.create(source=run, target=e, label='requires')
    return e


class ProjectTimelineViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('entity_timeline', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_has_data_true_when_project_has_dates(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['has_data'])

    def test_tasks_json_contains_project_bar(self):
        import json
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        project_tasks = [t for t in tasks if t['id'] == f'project-{self.project.pk}']
        self.assertEqual(len(project_tasks), 1)
        self.assertEqual(project_tasks[0]['custom_class'], 'gantt-bar-project')
        self.assertEqual(project_tasks[0]['start'], '2024-01-01')
        self.assertEqual(project_tasks[0]['end'], '2024-12-31')

    def test_tasks_json_contains_run_bar(self):
        import json
        run = make_run('Run Alpha', self.project)
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        run_tasks = [t for t in tasks if t['id'] == f'run-{run.pk}']
        self.assertEqual(len(run_tasks), 1)
        self.assertEqual(run_tasks[0]['custom_class'], 'gantt-bar-run')
        self.assertEqual(run_tasks[0]['start'], '2024-02-01')

    def test_tasks_json_contains_model_bar(self):
        import json
        run = make_run('Run Alpha', self.project)
        model = make_model('ModelX', run)
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        model_tasks = [t for t in tasks if t['id'] == f'model-{model.pk}']
        self.assertEqual(len(model_tasks), 1)
        self.assertEqual(model_tasks[0]['custom_class'], 'gantt-bar-model')
        self.assertEqual(model_tasks[0]['name'], 'Run Alpha / ModelX')

    def test_model_missing_dates_is_skipped(self):
        import json
        run = make_run('Run Beta', self.project)
        e = Entity.objects.create(family='default', kind='model', name='NoDateModel')
        EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'NoDateModel', 'description': ''},
        )
        EntityRelationship.objects.create(source=run, target=e, label='requires')
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        self.assertFalse(any(t['id'] == f'model-{e.pk}' for t in tasks))

    def test_milestones_context(self):
        from datetime import timedelta
        today = date.today()
        past_date = (today - timedelta(days=30)).isoformat()
        future_date = (today + timedelta(days=30)).isoformat()
        project = make_project(
            self.user,
            milestones=[
                {'name': 'Kickoff', 'date': future_date, 'description': 'Project start'},
                {'name': 'Review', 'date': past_date, 'description': 'Past review'},
            ],
        )
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.viewer_role
        )
        url = reverse('entity_timeline', kwargs={'pk': project.pk})
        response = self.client.get(url)
        milestones = response.context['milestones']
        self.assertEqual(len(milestones), 2)
        # sorted by date: past_date first, future_date second
        self.assertEqual(milestones[0]['date'], past_date)
        self.assertTrue(milestones[0]['is_past'])
        self.assertFalse(milestones[1]['is_past'])

    def test_has_data_false_when_project_missing_dates(self):
        import json
        e = Entity.objects.create(family='default', kind='project', name='NoDates')
        EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'NoDates', 'description': '', 'title': '',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'}},
        )
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.viewer_role
        )
        url = reverse('entity_timeline', kwargs={'pk': e.pk})
        response = self.client.get(url)
        self.assertFalse(response.context['has_data'])
