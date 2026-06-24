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


from pipes.diagram.models import DiagramRecord


def _make_run(project, user):
    run = Entity.objects.create(family='default', kind='project_run', name='Run1', created_by=user)
    EntityVersion.objects.create(entity=run, version=1, metadata={'name': 'Run1'}, is_current=True)
    EntityRelationship.objects.create(source=project, target=run, label='runs', created_by=user)
    return run


def _make_model(name, user):
    m = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(entity=m, version=1, metadata={'name': name, 'type': 'CE'}, is_current=True)
    return m


def _bind(user, entity, level):
    from django.contrib.contenttypes.models import ContentType
    ct = ContentType.objects.get_for_model(entity)
    role, _ = AccessRole.objects.get_or_create(name=f'Role{level}', defaults={'level': level})
    UserResourceBinding.objects.get_or_create(
        user=user,
        content_type=ct,
        object_id=entity.pk,
        defaults={'role': role},
    )


class ProjectRunLoadAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.user = User.objects.create_user(username='viewer2', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=1)
        EntityVersion.objects.create(entity=self.project, version=1, metadata={'name': 'P1'}, is_current=True)
        self.run = _make_run(self.project, self.user)

    def test_load_returns_200(self):
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertEqual(response.status_code, 200)

    def test_load_returns_required_keys(self):
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        for key in ['diagram_id', 'has_data', 'nodes', 'edges']:
            self.assertIn(key, response.data)

    def test_load_returns_only_model_nodes(self):
        model_a = _make_model('ModelA', self.user)
        model_b = _make_model('ModelB', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.run, target=model_b, label='requires', created_by=self.user)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        node_types = [n['type'] for n in response.data['nodes']]
        self.assertNotIn('project_run', node_types)
        self.assertNotIn('project', node_types)
        self.assertIn('model', node_types)
        self.assertEqual(len(response.data['nodes']), 2)

    def test_load_returns_handoff_edges_with_metadata(self):
        model_a = _make_model('ModelA', self.user)
        model_b = _make_model('ModelB', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.run, target=model_b, label='requires', created_by=self.user)
        EntityRelationship.objects.create(
            source=model_a, target=model_b, label='handoff',
            metadata={"handoffs": [{"description": "Load profiles", "scheduled_end": "2024-06-30", "scheduled_start": "", "notes": ""}]},
            created_by=self.user,
        )
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        edges = response.data['edges']
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]['label'], 'handoff')
        self.assertIn('data', edges[0])
        self.assertEqual(edges[0]['data']['handoffs'][0]['description'], 'Load profiles')

    def test_load_returns_no_non_handoff_edges(self):
        model_a = _make_model('ModelA', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        edge_labels = [e['label'] for e in response.data['edges']]
        self.assertNotIn('requires', edge_labels)

    def test_load_403_for_unauthenticated(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertIn(response.status_code, [401, 403])

    def test_load_has_data_true_when_diagram_populated(self):
        diagram = self.run.anchored_diagrams.filter(view='pipeline').first()
        diagram.data = {'nodes': [], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}
        diagram.save()
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertTrue(response.data['has_data'])


class ProjectRunSaveAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        self.user = User.objects.create_user(username='contrib2', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P2', created_by=self.user)
        _bind(self.user, self.project, level=2)
        EntityVersion.objects.create(entity=self.project, version=1, metadata={'name': 'P2'}, is_current=True)
        self.run = _make_run(self.project, self.user)

    def test_save_stores_diagram_data(self):
        payload = {'nodes': [{'id': '1'}], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}
        response = self.client.post(f'/api/projectrun/{self.run.pk}/save/', data=payload, format='json')
        self.assertEqual(response.status_code, 200)
        diagram = self.run.anchored_diagrams.filter(view='pipeline').first()
        diagram.refresh_from_db()
        self.assertEqual(diagram.data['nodes'][0]['id'], '1')

    def test_save_403_for_viewer(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        viewer = User.objects.create_user(username='viewer3', password='pass')
        _bind(viewer, self.project, level=1)
        self.client.force_authenticate(user=viewer)
        response = self.client.post(f'/api/projectrun/{self.run.pk}/save/', data={}, format='json')
        self.assertEqual(response.status_code, 403)
