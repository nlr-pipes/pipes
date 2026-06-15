from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.contrib.default.schemas.model import ModelHandoff, ModelTopology
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchemaV1
from pipes.family.models import Family


class ModelHandoffSchemaTest(TestCase):

    def test_valid_handoff(self):
        h = ModelHandoff(description='Load profiles', scheduled_end='2023-06-30')
        self.assertEqual(h.description, 'Load profiles')
        self.assertEqual(h.scheduled_end, '2023-06-30')
        self.assertEqual(h.scheduled_start, '')
        self.assertEqual(h.notes, '')

    def test_handoff_requires_description(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(scheduled_end='2023-06-30')

    def test_handoff_requires_scheduled_end(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(description='Load profiles')


class ModelTopologySchemaTest(TestCase):

    def test_valid_topology(self):
        t = ModelTopology(from_model='dsgrid', to_model='rpm')
        self.assertEqual(t.from_model, 'dsgrid')
        self.assertEqual(t.to_model, 'rpm')
        self.assertEqual(t.handoffs, [])

    def test_topology_with_handoffs(self):
        t = ModelTopology(
            from_model='dsgrid',
            to_model='rpm',
            handoffs=[ModelHandoff(description='EV locations', scheduled_end='2023-07-10')],
        )
        self.assertEqual(len(t.handoffs), 1)
        self.assertEqual(t.handoffs[0].description, 'EV locations')

    def test_topology_requires_from_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(to_model='rpm')

    def test_topology_requires_to_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(from_model='dsgrid')


class ProjectRunSchemaTopologyTest(TestCase):

    def test_topology_defaults_to_empty(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
        )
        self.assertEqual(pr.topology, [])

    def test_topology_is_parsed(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
            topology=[
                {'from_model': 'dsgrid', 'to_model': 'rpm', 'handoffs': []}
            ],
        )
        self.assertEqual(len(pr.topology), 1)
        self.assertEqual(pr.topology[0].from_model, 'dsgrid')


TOML_WITH_TOPOLOGY = """
[project]
name = "Test Project"
title = ""
description = "A test project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Alice"
last_name = "Smith"
email = "alice@example.com"
organization = "NREL"

[[project_runs]]
name = "Run1"
description = "First run"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

  [[project_runs.topology]]
  from_model = "ModelA"
  to_model = "ModelB"

    [[project_runs.topology.handoffs]]
    description = "Load profiles"
    scheduled_start = ""
    scheduled_end = "2024-06-30"
    notes = ""

  [[project_runs.models]]
  name = "ModelA"
  type = "Capacity Expansion"
  description = "Model A"
  modeling_team = "TeamA"
  scheduled_start = "2024-01-01"
  scheduled_end = "2024-06-30"

  [[project_runs.models]]
  name = "ModelB"
  type = "Production Cost"
  description = "Model B"
  modeling_team = "TeamA"
  scheduled_start = "2024-03-01"
  scheduled_end = "2024-12-31"

[[teams]]
name = "TeamA"
description = "Team A"
"""

TOML_NO_TOPOLOGY = """
[project]
name = "Test Project 2"
title = ""
description = "A test project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Alice"
last_name = "Smith"
email = "alice@example.com"
organization = "NREL"

[[project_runs]]
name = "Run1"
description = "First run"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

  [[project_runs.models]]
  name = "ModelA"
  type = "Capacity Expansion"
  description = "Model A"
  modeling_team = "TeamA"
  scheduled_start = "2024-01-01"
  scheduled_end = "2024-06-30"

  [[project_runs.models]]
  name = "ModelB"
  type = "Production Cost"
  description = "Model B"
  modeling_team = "TeamA"
  scheduled_start = "2024-03-01"
  scheduled_end = "2024-12-31"

[[teams]]
name = "TeamA"
description = "Team A"
"""


class ConfigSubmitTopologyTest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='admin', password='pass')
        self.client.force_authenticate(user=self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={
                'display_name': 'Default',
                'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
            },
        )

    def test_submit_creates_handoff_relationships(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': TOML_WITH_TOPOLOGY, 'format': 'TOML', 'name': 'test-config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        model_a = Entity.objects.get(kind='model', name='ModelA')
        model_b = Entity.objects.get(kind='model', name='ModelB')
        rel = EntityRelationship.objects.get(source=model_a, target=model_b, label='handoff')
        self.assertIsNotNone(rel)
        self.assertEqual(len(rel.metadata['handoffs']), 1)
        self.assertEqual(rel.metadata['handoffs'][0]['description'], 'Load profiles')
        self.assertEqual(rel.metadata['handoffs'][0]['scheduled_end'], '2024-06-30')

    def test_submit_with_empty_topology_creates_no_handoff_edges(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': TOML_NO_TOPOLOGY, 'format': 'TOML', 'name': 'test-config-no-topo'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(EntityRelationship.objects.filter(label='handoff').exists())
