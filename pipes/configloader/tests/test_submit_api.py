from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configloader.models import ConfigRecord
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project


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

    def test_submit_valid_toml_creates_project_and_config_record(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(ConfigRecord.objects.filter(status=ConfigRecord.Status.SUBMITTED).exists())
        self.assertTrue(Project.objects.filter(metadata__name='testproj').exists())
        self.assertTrue(IntakeRecord.objects.exists())

    def test_submit_creates_intake_record_linking_config_to_project(self):
        self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
            format='json',
        )
        config = ConfigRecord.objects.get(status=ConfigRecord.Status.SUBMITTED)
        project = Project.objects.get(metadata__name='testproj')
        from django.contrib.contenttypes.models import ContentType
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            IntakeRecord.objects.filter(
                source_content_type=ct_config,
                source_object_id=config.pk,
                target_content_type=ct_project,
                target_object_id=project.pk,
            ).exists()
        )

    def test_submit_invalid_content_returns_400_no_record_created(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': 'type = "project"\n[project]\nname = ""', 'format': 'TOML', 'name': 'Bad'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', response.data)
        self.assertFalse(ConfigRecord.objects.exists())
        self.assertFalse(Project.objects.exists())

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
