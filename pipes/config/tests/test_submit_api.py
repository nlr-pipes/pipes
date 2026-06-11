from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityRelationship
from pipes.family.models import Family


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

MULTI_KIND_TOML = """
[project]
name = "multiproj"
title = "Multi-Kind Test"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Alice"
last_name = "Smith"
email = "alice@example.com"

[[project_runs]]
name = "run_1"
scheduled_start = "2024-02-01"
scheduled_end = "2024-06-30"

[[project_runs.models]]
name = "reeds"
type = "Capacity Expansion"
description = "ReEDS model"
modeling_team = "reeds_team"
scheduled_start = "2024-02-01"
scheduled_end = "2024-05-31"

[[teams]]
name = "reeds_team"
description = "ReEDS modeling team"

[[teams.members]]
first_name = "Bob"
last_name = "Jones"
email = "bob@example.com"
"""


class ConfigSubmitAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass123!!')
        self.client.force_authenticate(user=self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={
                'display_name': 'Default',
                'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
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

    def test_submit_multi_kind_creates_all_entities(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': MULTI_KIND_TOML, 'format': 'TOML', 'name': 'Multi Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        config_record = ConfigRecord.objects.get(pk=response.data['id'])
        self.assertEqual(config_record.entities.count(), 4)  # project + run + model + team
        self.assertTrue(Entity.objects.filter(kind='project', name='multiproj').exists())
        self.assertTrue(Entity.objects.filter(kind='project_run', name='run_1').exists())
        self.assertTrue(Entity.objects.filter(kind='model', name='reeds').exists())
        self.assertTrue(Entity.objects.filter(kind='team', name='reeds_team').exists())

    def test_submit_multi_kind_creates_relationships(self):
        self.client.post(
            '/api/config/submit/',
            data={'content': MULTI_KIND_TOML, 'format': 'TOML', 'name': 'Multi Config'},
            format='json',
        )
        project = Entity.objects.get(kind='project', name='multiproj')
        run = Entity.objects.get(kind='project_run', name='run_1')
        model = Entity.objects.get(kind='model', name='reeds')
        team = Entity.objects.get(kind='team', name='reeds_team')

        self.assertTrue(
            EntityRelationship.objects.filter(source=project, target=run, label='runs').exists()
        )
        self.assertTrue(
            EntityRelationship.objects.filter(source=run, target=model, label='requires').exists()
        )
        self.assertTrue(
            EntityRelationship.objects.filter(source=team, target=model, label='affiliated').exists()
        )

    def test_submit_project_only_no_relationships(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Simple Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(EntityRelationship.objects.count(), 0)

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

    def test_submit_creates_contains_edge_for_team(self):
        """project →[_contains]→ team edge is written on submit."""
        payload = {
            'name': 'test-config',
            'format': 'TOML',
            'content': (
                '[project]\n'
                'name = "proj1"\n'
                'description = ""\n'
                'owner = {email = "a@b.com", first_name = "A", last_name = "B", organization = "Org"}\n'
                'scheduled_start = "2024-01-01"\n'
                'scheduled_end = "2024-12-31"\n'
                '\n'
                '[[teams]]\n'
                'name = "team1"\n'
                'description = "First team"\n'
            ),
        }
        response = self.client.post('/api/config/submit/', payload, format='json')
        self.assertEqual(response.status_code, 201)

        project_pk = response.data['entity_id']
        project = Entity.objects.get(pk=project_pk)
        team = Entity.objects.get(family='default', kind='team', name='team1')

        self.assertTrue(
            EntityRelationship.objects.filter(
                source=project, target=team, label='_contains'
            ).exists(),
            "Expected project →[_contains]→ team edge",
        )
