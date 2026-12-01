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


class ProjectTeamListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_team_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_teams(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['teams']), [])

    def test_returns_teams_linked_via_contains(self):
        team = make_team('Alpha Team', members=[{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}])
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['teams']), 1)
        self.assertEqual(response.context['teams'][0]['name'], 'Alpha Team')
        self.assertEqual(response.context['teams'][0]['member_count'], 1)

    def test_team_without_affiliated_model_shows_empty_models(self):
        team = make_team('Solo Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.context['teams'][0]['affiliated_models'], [])

    def test_team_with_affiliated_model(self):
        team = make_team('Model Team')
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=model, label='affiliated')
        response = self.client.get(self.url)
        models = response.context['teams'][0]['affiliated_models']
        self.assertEqual(len(models), 1)
        self.assertEqual(models[0].name, 'SolarModel')

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_does_not_return_teams_from_other_projects(self):
        other_project = make_project(self.user)
        other_team = make_team('Other Team')
        EntityRelationship.objects.create(source=other_project, target=other_team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['teams']), [])


class ProjectTeamListNewButtonTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='nb', password='pass')
        self.project = make_project(self.user)
        self.url = reverse('project_team_list', kwargs={'pk': self.project.pk})
        self.create_url = reverse('project_team_create', args=[self.project.pk])
        self.client.force_login(self.user)

    def bind(self, name, level):
        UserResourceBinding.objects.create(
            user=self.user,
            content_type=ContentType.objects.get_for_model(Entity),
            object_id=self.project.pk,
            role=make_role(name, level),
        )

    def test_editor_sees_the_new_team_button(self):
        self.bind('Editor', 3)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_editor'])
        body = response.content.decode()
        self.assertIn(f'href="{self.create_url}"', body)
        self.assertIn('New Team', body)

    def test_viewer_and_contributor_do_not(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            UserResourceBinding.objects.all().delete()
            self.bind(name, level)
            response = self.client.get(self.url)
            self.assertFalse(response.context['is_editor'], name)
            self.assertNotIn(self.create_url, response.content.decode(), name)

    def test_superuser_sees_the_button(self):
        self.user.is_superuser = True
        self.user.save()
        response = self.client.get(self.url)
        self.assertIn(self.create_url, response.content.decode())
