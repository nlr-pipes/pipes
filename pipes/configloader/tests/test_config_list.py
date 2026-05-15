from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project


class ConfigRecordListViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.viewer = User.objects.create_user(username='viewer', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')

    def _make_config(self, user, status=ConfigRecord.Status.DRAFT):
        return ConfigRecord.objects.create(name='cfg', format='TOML', created_by=user, status=status)

    def _bind_user(self, user, obj, role_name):
        role = AccessRole.objects.get(name=role_name)
        ct = ContentType.objects.get_for_model(obj.__class__)
        UserResourceBinding.objects.get_or_create(
            user=user, content_type=ct, object_id=obj.pk, defaults={'role': role}
        )

    def test_explicit_binding_surfaces_record(self):
        config = self._make_config(self.owner)
        self._bind_user(self.viewer, config, 'Viewer')
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(config, response.context['config_records'])

    def test_no_binding_hides_record(self):
        config = self._make_config(self.owner)
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(config, response.context['config_records'])

    def test_inferred_access_via_intake_record_surfaces_submitted_config(self):
        config = self._make_config(self.owner, status=ConfigRecord.Status.SUBMITTED)
        project = Project.objects.create(
            metadata={
                'name': 'proj1', 'title': 'T',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
            },
            created_by=self.owner,
        )
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config, source_object_id=config.pk,
            target_content_type=ct_project, target_object_id=project.pk,
            created_by=self.owner,
        )
        self._bind_user(self.viewer, project, 'Viewer')
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(config, response.context['config_records'])

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.get(reverse('config_record_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])
