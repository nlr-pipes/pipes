from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from django.contrib.contenttypes.models import ContentType


def make_entity(family, kind, name, user, metadata=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata=metadata or {'name': name},
    )
    return e


class ProjectDatasetViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct,
            object_id=self.project.pk, role=role)

        self.project_run = make_entity('default', 'project_run', 'run1', self.user,
            metadata={'name': 'run1', 'description': 'r',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-09-30'})
        self.model = make_entity('default', 'model', 'dsgrid', self.user,
            metadata={'name': 'dsgrid', 'type': 'Demand', 'description': 'd',
                      'modeling_team': 't', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-04-30'})
        self.model_run = make_entity('default', 'model_run', 'mr1', self.user,
            metadata={'name': 'mr1', 'description': 'run1', 'version': '1.0'})
        self.dataset = make_entity('default', 'dataset', 'ds1', self.user,
            metadata={'name': 'ds1', 'description': 'dataset1', 'version': '1.0',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})

        EntityRelationship.objects.create(source=self.project, target=self.project_run,
            label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.project_run, target=self.model,
            label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.model, target=self.model_run,
            label='performs', created_by=self.user)
        EntityRelationship.objects.create(source=self.model_run, target=self.dataset,
            label='produced', created_by=self.user)

    def test_list_get_200(self):
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_list_shows_dataset(self):
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        response = self.client.get(url)
        self.assertContains(response, 'ds1')

    def test_detail_get_200(self):
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_removes_entity(self):
        url = reverse('project_dataset_delete', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.dataset.pk).exists())

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)
