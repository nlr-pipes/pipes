from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_project(user=None):
    e = Entity.objects.create(family='default', kind='project', name='proj1', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test Project', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_run(project, name, description='', scheduled_start='2024-01-01', scheduled_end='2024-06-30', user=None):
    e = Entity.objects.create(family='default', kind='project_run', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': description,
            'scheduled_start': scheduled_start, 'scheduled_end': scheduled_end,
        },
    )
    EntityRelationship.objects.create(source=project, target=e, label='runs')
    return e


def make_model(name, user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectRunListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_run_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_runs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['project_runs']), [])

    def test_returns_runs_linked_via_runs_edge(self):
        run = make_run(self.project, 'Run1', description='First run')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['project_runs']), 1)
        self.assertEqual(response.context['project_runs'][0]['meta']['name'], 'Run1')

    def test_model_count_is_correct(self):
        run = make_run(self.project, 'Run1')
        model_a = make_model('ModelA')
        model_b = make_model('ModelB')
        EntityRelationship.objects.create(source=run, target=model_a, label='requires')
        EntityRelationship.objects.create(source=run, target=model_b, label='requires')
        response = self.client.get(self.url)
        self.assertEqual(response.context['project_runs'][0]['model_count'], 2)

    def test_run_with_no_models_has_zero_count(self):
        make_run(self.project, 'Run1')
        response = self.client.get(self.url)
        self.assertEqual(response.context['project_runs'][0]['model_count'], 0)

    def test_does_not_return_runs_from_other_projects(self):
        other_project = make_project(self.user)
        make_run(other_project, 'OtherRun')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['project_runs']), [])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_run_name_appears_in_rendered_html(self):
        make_run(self.project, 'RunAlpha', description='Alpha run')
        response = self.client.get(self.url)
        self.assertContains(response, 'RunAlpha')
