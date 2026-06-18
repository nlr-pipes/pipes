import os

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole
from pipes.config.models import ConfigRecord
from pipes.family.models import Family


TOML_FIXTURE = open(
    os.path.join(os.path.dirname(__file__), 'data', 'test-project.toml')
).read()


class ConfigRecordUpdateViewGetTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.record = ConfigRecord.objects.create(
            name='test-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )

    def test_url_resolves(self):
        url = reverse('myspace_config_record_update', kwargs={'pk': self.record.pk})
        self.assertIsNotNone(url)

    def test_get_returns_200(self):
        url = reverse('myspace_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_get_returns_404_for_missing_record(self):
        url = reverse('myspace_config_record_update', kwargs={'pk': 99999})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('myspace_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])


class ConfigRecordUpdateViewPostTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u2', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.record = ConfigRecord.objects.create(
            name='upd-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )
        self.url = reverse('myspace_config_record_update', kwargs={'pk': self.record.pk})

    def test_save_updates_record_name(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'renamed', 'format': 'TOML', 'content': '',
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.name, 'renamed')

    def test_save_with_valid_content_sets_validated_status(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

    def test_save_missing_name_returns_200_with_error(self):
        response = self.client.post(self.url, {
            'action': 'save', 'name': '', 'format': 'TOML', 'content': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Name is required')

    def test_submit_creates_project_entity_and_redirects(self):
        # First validate
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

        response = self.client.post(self.url, {
            'action': 'submit', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        self.assertIn('overview', response['Location'])
