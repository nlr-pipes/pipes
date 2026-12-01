from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


def _bind(user, entity, level=1):
    role, _ = AccessRole.objects.get_or_create(name=f'Role{level}', defaults={'level': level})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=entity.pk,
        defaults={'role': role},
    )


class PipelineLoadAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=1)
        EntityVersion.objects.create(
            entity=self.project, version=1,
            metadata={'name': 'P1'}, is_current=True,
        )

    def test_load_returns_200(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_load_response_has_required_keys(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertIn('diagram_id', response.data)
        self.assertIn('has_data', response.data)
        self.assertIn('nodes', response.data)
        self.assertIn('edges', response.data)

    def test_load_has_data_false_on_empty_diagram(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertFalse(response.data['has_data'])

    def test_load_includes_project_node(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        node_ids = [n['id'] for n in response.data['nodes']]
        self.assertIn(str(self.project.pk), node_ids)

    def test_load_includes_downstream_entities(self):
        run = Entity.objects.create(family='default', kind='project_run', name='Run1', created_by=self.user)
        EntityVersion.objects.create(entity=run, version=1, metadata={'name': 'Run1'}, is_current=True)
        EntityRelationship.objects.create(source=self.project, target=run, label='runs', created_by=self.user)
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        node_ids = [n['id'] for n in response.data['nodes']]
        self.assertIn(str(run.pk), node_ids)

    def test_load_401_for_unauthenticated(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertIn(response.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_load_excludes_private_edges(self):
        run = Entity.objects.create(family='default', kind='project_run', name='Run1', created_by=self.user)
        EntityVersion.objects.create(entity=run, version=1, metadata={'name': 'Run1'}, is_current=True)
        EntityRelationship.objects.create(source=self.project, target=run, label='_contains', created_by=self.user)
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        edge_labels = [e['label'] for e in response.data['edges']]
        self.assertNotIn('_contains', edge_labels)

    def test_load_has_data_true_when_diagram_has_data(self):
        # Simulate a previously saved diagram that includes a position for every
        # current domain node — the API returns has_data=True only when all live
        # nodes have stored positions (so the frontend skips ELK layout).
        diagram = self.project.anchored_diagrams.filter(view='pipeline').first()
        diagram.data = {
            'nodes': [{'id': str(self.project.pk), 'position': {'x': 10, 'y': 20}}],
            'edges': [],
            'viewport': {'x': 0, 'y': 0, 'zoom': 1},
        }
        diagram.save()
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertTrue(response.data['has_data'])


class PipelineSaveAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        self.user = User.objects.create_user(username='contributor', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=2)

    def test_save_stores_reactflow_json(self):
        payload = {
            'nodes': [{'id': '1', 'position': {'x': 10, 'y': 20}, 'data': {}}],
            'edges': [],
            'viewport': {'x': 0, 'y': 0, 'zoom': 1},
        }
        response = self.client.post(
            f'/api/pipeline/{self.project.pk}/save/',
            data=payload, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        diagram = self.project.anchored_diagrams.filter(view='pipeline').first()
        diagram.refresh_from_db()
        self.assertEqual(diagram.data['nodes'][0]['id'], '1')

    def test_save_403_for_viewer(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        viewer = User.objects.create_user(username='viewer', password='pass')
        _bind(viewer, self.project, level=1)
        self.client.force_authenticate(user=viewer)
        payload = {'nodes': [], 'edges': [], 'viewport': {}}
        response = self.client.post(
            f'/api/pipeline/{self.project.pk}/save/',
            data=payload, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class PipelineMetadataAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        self.user = User.objects.create_user(username='editor', password='pass')
        self.client.force_authenticate(user=self.user)
        self.entity = Entity.objects.create(family='default', kind='model', name='M1', created_by=self.user)
        _bind(self.user, self.entity, level=3)
        self.version = EntityVersion.objects.create(
            entity=self.entity, version=1,
            metadata={'name': 'M1', 'description': 'old'}, is_current=True,
        )

    def test_metadata_save_updates_current_version(self):
        response = self.client.post(
            f'/api/pipeline/metadata/{self.entity.pk}/',
            data={'metadata': {'name': 'M1', 'description': 'new'}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.version.refresh_from_db()
        self.assertEqual(self.version.metadata['description'], 'new')

    def test_metadata_save_403_for_contributor(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        contributor = User.objects.create_user(username='contrib', password='pass')
        _bind(contributor, self.entity, level=2)
        self.client.force_authenticate(user=contributor)
        response = self.client.post(
            f'/api/pipeline/metadata/{self.entity.pk}/',
            data={'metadata': {'name': 'X'}}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class PipelineMetadataCompleteLockTest(APITestCase):

    def setUp(self):
        from django.utils import timezone
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        self.user = User.objects.create_user(username='editor', password='pass')
        self.client.force_authenticate(user=self.user)
        self.entity = Entity.objects.create(family='default', kind='model', name='M1', created_by=self.user)
        _bind(self.user, self.entity, level=3)
        self.version = EntityVersion.objects.create(
            entity=self.entity, version=1,
            metadata={'name': 'M1', 'description': 'old'}, is_current=True,
        )
        self.url = f'/api/pipeline/metadata/{self.entity.pk}/'
        self.timezone = timezone

    def _complete(self):
        self.entity.completed_at = self.timezone.now()
        self.entity.save(update_fields=['completed_at'])

    def test_complete_entity_answers_409_with_the_lock_message_and_saves_nothing(self):
        self._complete()
        response = self.client.post(
            self.url, data={'metadata': {'name': 'M1', 'description': 'new'}}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.json()['error'],
            'This Model is Complete and cannot be changed here. Reopen it first.',
        )
        self.version.refresh_from_db()
        self.assertEqual(self.version.metadata['description'], 'old')

    def test_complete_task_by_status_answers_409(self):
        self.version.metadata = {'name': 'M1', 'status': 'SUCCESS'}
        self.version.save()
        self.entity.kind = 'task'
        self.entity.save(update_fields=['kind'])
        response = self.client.post(self.url, data={'metadata': {'name': 'M1'}}, format='json')
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_planning_entity_still_saves(self):
        response = self.client.post(
            self.url, data={'metadata': {'name': 'M1', 'description': 'new'}}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_kind_without_a_stage_still_saves(self):
        self.entity.kind = 'team'
        self.entity.save(update_fields=['kind'])
        self.entity.completed_at = self.timezone.now()
        self.entity.save(update_fields=['completed_at'])
        response = self.client.post(self.url, data={'metadata': {'name': 'x'}}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
