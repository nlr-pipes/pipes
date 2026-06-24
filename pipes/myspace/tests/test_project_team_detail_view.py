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
            'name': 'Hydrogen Analysis', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_team(name, members=None, description='', user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': description, 'members': members or []},
    )
    return e


def make_model_entity(name, user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': ''},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectTeamDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.team = make_team(
            'Alpha Team',
            description='Alpha description',
            members=[{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}],
        )
        EntityRelationship.objects.create(source=self.project, target=self.team, label='_contains')
        self.url = reverse('project_team_detail', kwargs={
            'project_pk': self.project.pk,
            'team_pk': self.team.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_team(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['team_entity'].pk, self.team.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['team_meta']
        self.assertEqual(meta['name'], 'Alpha Team')
        self.assertEqual(meta['description'], 'Alpha description')
        self.assertEqual(len(meta['members']), 1)

    def test_context_has_affiliated_models(self):
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.team, target=model, label='affiliated')
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['affiliated_models']), 1)
        self.assertEqual(list(response.context['affiliated_models'])[0].name, 'SolarModel')

    def test_team_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_team_detail', kwargs={
            'project_pk': other_project.pk,
            'team_pk': self.team.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_no_affiliated_models_returns_empty(self):
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['affiliated_models']), [])
