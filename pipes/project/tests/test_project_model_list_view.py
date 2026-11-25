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
                      scheduled_start='2024-01-01', scheduled_end='2024-12-31', user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'type': type,
            'description': description,
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_model_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_models(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['models']), [])

    def test_returns_models_linked_via_contains(self):
        model = make_model_entity('SolarModel', type='Capacity Expansion', description='Solar model')
        EntityRelationship.objects.create(source=self.project, target=model, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['models']), 1)
        self.assertEqual(response.context['models'][0]['name'], 'SolarModel')
        self.assertEqual(response.context['models'][0]['type'], 'Capacity Expansion')
        self.assertEqual(response.context['models'][0]['description'], 'Solar model')

    def test_models_sorted_by_name(self):
        m1 = make_model_entity('Zebra')
        m2 = make_model_entity('Alpha')
        EntityRelationship.objects.create(source=self.project, target=m1, label='_contains')
        EntityRelationship.objects.create(source=self.project, target=m2, label='_contains')
        response = self.client.get(self.url)
        names = [m['name'] for m in response.context['models']]
        self.assertEqual(names, ['Alpha', 'Zebra'])

    def test_does_not_return_models_from_other_projects(self):
        other_project = make_project(self.user)
        other_model = make_model_entity('OtherModel')
        EntityRelationship.objects.create(source=other_project, target=other_model, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['models']), [])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
