from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity
from pipes.registry.models import ValidatorEntry


VALID_TOML = """
type = "project"

[project]
name = "testproj"
title = "Test Project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Joe"
last_name = "Shmo"
email = "joe@example.com"
username = "jshmo"
"""


class ConfigSubmitAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass123!!')
        self.client.force_authenticate(user=self.user)
        ValidatorEntry.objects.get_or_create(
            family='default',
            defaults={
                'display_name': 'Default',
                'python_path': 'pipes.registry.families.default.validators.DefaultValidator',
                'is_builtin': True,
            },
        )

    def test_submit_valid_toml_creates_entity_and_config_record(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('id', response.data)
        self.assertIn('entity_id', response.data)
        config_record = ConfigRecord.objects.get(pk=response.data['id'])
        self.assertEqual(config_record.status, ConfigRecord.Status.SUBMITTED)
        self.assertTrue(Entity.objects.filter(kind='project', name='testproj').exists())
        self.assertEqual(config_record.entities.count(), 1)

    def test_submit_invalid_content_returns_400_no_record_created(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': 'type = "project"\n[project]\nname = ""', 'format': 'TOML', 'name': 'Bad'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', response.data)
        self.assertFalse(ConfigRecord.objects.exists())
        self.assertFalse(Entity.objects.exists())

    def test_submit_unauthenticated_returns_401(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'X'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_submit_missing_content_returns_400(self):
        response = self.client.post('/api/config/submit/', data={}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
