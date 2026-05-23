from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion
from pipes.registry.models import ValidatorEntry


VALID_TOML = """
type = "project"

[project]
name = "bindtest"
title = "Binding Test Project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Jane"
last_name = "Doe"
email = "jane@example.com"
username = "jdoe"
"""


class ConfigSubmitEntityCreationTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='submitter', password='pass123!!')
        self.client.force_authenticate(user=self.user)
        ValidatorEntry.objects.get_or_create(
            family='default',
            defaults={
                'display_name': 'Default',
                'python_path': 'pipes.registry.families.default.validators.DefaultValidator',
                'is_builtin': True,
            },
        )

    def test_submit_creates_entity_with_correct_family_and_kind(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Bind Test Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        entity = Entity.objects.get(pk=response.data['entity_id'])
        self.assertEqual(entity.kind, 'project')
        self.assertEqual(entity.family, 'default')
        self.assertEqual(entity.name, 'bindtest')

    def test_submit_creates_entity_version_with_metadata(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Version Test Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        entity = Entity.objects.get(pk=response.data['entity_id'])
        version = EntityVersion.objects.get(entity=entity, version=1)
        self.assertTrue(version.is_current)
        self.assertEqual(version.schema_version, 'v1')
        self.assertEqual(version.metadata['name'], 'bindtest')

    def test_submit_populates_config_record_entities_m2m(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'M2M Test Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        config_record = ConfigRecord.objects.get(pk=response.data['id'])
        self.assertEqual(config_record.entities.count(), 1)
        linked_entity = config_record.entities.first()
        self.assertEqual(linked_entity.pk, response.data['entity_id'])
