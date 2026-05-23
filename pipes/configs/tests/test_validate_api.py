from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configs.models import ConfigRecord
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


class ConfigValidateAPITest(APITestCase):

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

    def test_validate_valid_toml_returns_200(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(ConfigRecord.objects.exists())

    def test_validate_invalid_content_returns_400(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': 'type = "unknown"', 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', response.data)

    def test_validate_bad_toml_syntax_returns_400(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': '!!! invalid toml !!!', 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_validate_does_not_persist_anything(self):
        self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertFalse(ConfigRecord.objects.exists())

    def test_validate_unauthenticated_returns_401(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
