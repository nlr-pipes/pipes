from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_binding(user, entity, role):
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.create(
        user=user, content_type=ct, object_id=entity.pk, role=role
    )


class ProjectDeleteViewTest(TestCase):

    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')

        self.project = Entity.objects.create(
            family='default', kind='project', name='myproj', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={
                'name': 'myproj',
                'owner': {'email': 'a@b.com', 'first_name': 'A', 'last_name': 'B'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
        )
        make_binding(self.user, self.project, self.admin_role)

        self.run = Entity.objects.create(
            family='default', kind='project_run', name='run_1', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.run, version=1, is_current=True,
            metadata={'name': 'run_1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-06-30'},
        )
        EntityRelationship.objects.create(
            source=self.project, target=self.run, label='runs', created_by=self.user
        )

        self.model = Entity.objects.create(
            family='default', kind='model', name='reeds', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.model, version=1, is_current=True,
            metadata={'name': 'reeds', 'type': 'Capacity Expansion', 'description': 'ReEDS',
                      'modeling_team': 'team1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-05-31'},
        )
        EntityRelationship.objects.create(
            source=self.run, target=self.model, label='requires', created_by=self.user
        )

        self.url = reverse('project_delete', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_delete_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)

    def test_delete_viewer_gets_403(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        make_binding(viewer, self.project, self.viewer_role)
        self.client.force_login(viewer)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_delete_removes_project(self):
        self.client.post(self.url)
        self.assertFalse(Entity.objects.filter(pk=self.project.pk).exists())

    def test_delete_removes_descendants(self):
        self.client.post(self.url)
        self.assertFalse(Entity.objects.filter(pk=self.run.pk).exists())
        self.assertFalse(Entity.objects.filter(pk=self.model.pk).exists())

    def test_delete_removes_all_relationships(self):
        self.client.post(self.url)
        self.assertEqual(
            EntityRelationship.objects.filter(
                source_id__in=[self.project.pk, self.run.pk, self.model.pk]
            ).count(),
            0,
        )

    def test_delete_redirects_to_project_list(self):
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse('project_list'))

    def test_delete_writes_note_to_config_record(self):
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        config.entities.add(self.project)
        config.entities.add(self.run)
        self.client.post(self.url)
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('myproj', config.note)

    def test_overview_shows_delete_button_for_admin(self):
        from django.core.management import call_command
        call_command('sync_families', verbosity=0)
        overview_url = reverse('project_overview', kwargs={'pk': self.project.pk})
        response = self.client.get(overview_url)
        self.assertContains(response, 'Delete Project')

    def test_overview_hides_delete_button_for_viewer(self):
        from django.core.management import call_command
        call_command('sync_families', verbosity=0)
        viewer = User.objects.create_user(username='viewer2', password='pass')
        make_binding(viewer, self.project, self.viewer_role)
        self.client.force_login(viewer)
        overview_url = reverse('project_overview', kwargs={'pk': self.project.pk})
        response = self.client.get(overview_url)
        self.assertNotContains(response, 'Delete Project')
