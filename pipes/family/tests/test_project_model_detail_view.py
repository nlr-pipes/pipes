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


def make_model_entity(name, type='Capacity Expansion', description='A model',
                      modeling_team='Alpha Team', scheduled_start='2024-01-01',
                      scheduled_end='2024-12-31', user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'type': type,
            'description': description,
            'modeling_team': modeling_team,
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    return e


def make_team(name, user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': '', 'members': []},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.model = make_model_entity(
            'SolarModel', type='Capacity Expansion', description='Solar capacity model'
        )
        EntityRelationship.objects.create(source=self.project, target=self.model, label='_contains')
        self.url = reverse('project_model_detail', kwargs={
            'project_pk': self.project.pk,
            'model_pk': self.model.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_model(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['model_entity'].pk, self.model.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['model_meta']
        self.assertEqual(meta['name'], 'SolarModel')
        self.assertEqual(meta['type'], 'Capacity Expansion')
        self.assertEqual(meta['description'], 'Solar capacity model')

    def test_no_affiliated_team_returns_none(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context['affiliated_team'])

    def test_context_has_affiliated_team(self):
        team = make_team('Alpha Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=self.model, label='affiliated')
        response = self.client.get(self.url)
        self.assertIsNotNone(response.context['affiliated_team'])
        self.assertEqual(response.context['affiliated_team'].name, 'Alpha Team')

    def test_model_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_model_detail', kwargs={
            'project_pk': other_project.pk,
            'model_pk': self.model.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_affiliated_team_from_other_project_is_excluded(self):
        # A team under a different project with an affiliated edge to the model
        # must NOT appear as the affiliated_team on this project's detail page.
        other_project = make_project(self.user)
        foreign_team = make_team('Foreign Team')
        EntityRelationship.objects.create(source=other_project, target=foreign_team, label='_contains')
        EntityRelationship.objects.create(source=foreign_team, target=self.model, label='affiliated')
        response = self.client.get(self.url)
        self.assertIsNone(response.context['affiliated_team'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
