from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.config.models import ConfigRecord
from pipes.family.models import Family


class ConfigRecordUpdateViewGetTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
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
