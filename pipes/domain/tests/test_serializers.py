from django.test import TestCase

from pipes.diagrams.models import DiagramRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.serializers import serialize_diagram


def make_entity(kind='project', name='E'):
    return Entity.objects.create(family='default', kind=kind, name=name)


def make_version(entity, version=1, metadata=None):
    return EntityVersion.objects.create(
        entity=entity,
        version=version,
        metadata=metadata or {'name': entity.name},
        is_current=True,
    )


class SerializeDiagramTest(TestCase):
    def setUp(self):
        self.diagram = DiagramRecord.objects.create(name='Test Diagram', family='default')
        self.project = make_entity(kind='project', name='Project A')
        self.phase = make_entity(kind='phase', name='Phase 1')
        make_version(self.project)
        make_version(self.phase)
        EntityRelationship.objects.create(source=self.project, target=self.phase)
        self.diagram.entities.add(self.project, self.phase)

    def test_returns_nodes_and_edges_keys(self):
        result = serialize_diagram(self.diagram)
        self.assertIn('nodes', result)
        self.assertIn('edges', result)

    def test_nodes_count_matches_entities(self):
        result = serialize_diagram(self.diagram)
        self.assertEqual(len(result['nodes']), 2)

    def test_node_has_required_fields(self):
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertIn('id', node)
        self.assertIn('type', node)
        self.assertIn('position', node)
        self.assertIn('data', node)
        self.assertEqual(node['type'], 'project')
        self.assertIn('_version', node['data'])

    def test_edges_count_matches_relationships(self):
        result = serialize_diagram(self.diagram)
        self.assertEqual(len(result['edges']), 1)

    def test_edge_has_required_fields(self):
        result = serialize_diagram(self.diagram)
        edge = result['edges'][0]
        self.assertIn('id', edge)
        self.assertIn('source', edge)
        self.assertIn('target', edge)
        self.assertIn('label', edge)
        self.assertEqual(edge['source'], str(self.project.pk))
        self.assertEqual(edge['target'], str(self.phase.pk))

    def test_layout_positions_applied(self):
        self.diagram.layout = {
            'nodes': {str(self.project.pk): {'x': 100, 'y': 200}}
        }
        self.diagram.save()
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertEqual(node['position']['x'], 100)
        self.assertEqual(node['position']['y'], 200)

    def test_empty_diagram_returns_empty_lists(self):
        empty_diagram = DiagramRecord.objects.create(name='Empty', family='default')
        result = serialize_diagram(empty_diagram)
        self.assertEqual(result['nodes'], [])
        self.assertEqual(result['edges'], [])

    def test_only_current_version_used(self):
        # Add an older non-current version
        EntityVersion.objects.filter(entity=self.project).update(is_current=False)
        EntityVersion.objects.create(
            entity=self.project, version=2,
            metadata={'name': 'Project A v2'}, is_current=True
        )
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertEqual(node['data']['_version'], 2)
