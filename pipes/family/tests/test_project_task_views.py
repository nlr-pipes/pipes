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


class ProjectTaskViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        editor_role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})

        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=self.project.pk, role=admin_role,
        )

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
        self.task = make_entity('default', 'task', 'task1', self.user,
            metadata={
                'name': 'task1',
                'label': 'QAQC',
                'description': 'A test task',
                'status': 'PENDING',
                'steps': [],
                'input_datasets': [],
                'output_datasets': [],
                'input_parameters': {},
                'output_values': {},
                'logs': '',
                'notes': '',
            })

        EntityRelationship.objects.create(
            source=self.project, target=self.project_run, label='runs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.project_run, target=self.model, label='requires', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model, target=self.model_run, label='performs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model_run, target=self.dataset, label='produced', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.dataset, target=self.task, label='requires', created_by=self.user)

        # Second user with no access
        self.other_user = User.objects.create_user(username='u2', password='pass')
        # Editor user for delete tests
        self.editor_user = User.objects.create_user(username='u3', password='pass')
        UserResourceBinding.objects.create(
            user=self.editor_user, content_type=ct,
            object_id=self.project.pk, role=editor_role,
        )
        # Viewer user
        self.viewer_user = User.objects.create_user(username='u4', password='pass')
        UserResourceBinding.objects.create(
            user=self.viewer_user, content_type=ct,
            object_id=self.project.pk, role=viewer_role,
        )

    # --- List view ---

    def test_list_get_200(self):
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_list_shows_task(self):
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertContains(self.client.get(url), 'task1')

    def test_list_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_list_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_list_viewer_can_view(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    # --- Detail view ---

    def test_detail_get_200(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_detail_shows_task_name(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'task1')

    def test_detail_shows_label(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'QAQC')

    def test_detail_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_detail_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other', self.user,
            metadata={'name': 'other', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_detail', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_detail_can_delete_shown_for_editor(self):
        self.client.force_login(self.editor_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'Delete')

    def test_detail_delete_hidden_for_viewer(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'deleteTaskModal')

    # --- Delete view ---

    def test_delete_removes_task_entity(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_redirects_to_task_list(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertRedirects(response, reverse('project_task_list', kwargs={'pk': self.project.pk}))

    def test_delete_editor_can_delete(self):
        self.client.force_login(self.editor_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_viewer_forbidden(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_delete_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other2', self.user,
            metadata={'name': 'other2', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_delete', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 404)

    # --- Inline tasks on dataset detail ---

    def test_dataset_detail_shows_inline_task(self):
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        self.assertContains(self.client.get(url), 'task1')

    def test_dataset_detail_empty_tasks_message(self):
        # dataset with no tasks
        dataset2 = make_entity('default', 'dataset', 'ds2', self.user,
            metadata={'name': 'ds2', 'version': '1.0', 'description': '',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})
        EntityRelationship.objects.create(
            source=self.model_run, target=dataset2, label='produced', created_by=self.user)
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': dataset2.pk,
        })
        response = self.client.get(url)
        self.assertNotContains(response, 'task1')
        self.assertContains(response, 'No tasks yet')
