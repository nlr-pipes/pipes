from django.contrib.auth.models import User
from django.test import TestCase

from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class PipelineDiagramSignalTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')

    def _make_entity(self, kind, name='Test'):
        return Entity.objects.create(
            family='default', kind=kind, name=name, created_by=self.user
        )

    def test_project_entity_creation_creates_pipeline_diagram(self):
        entity = self._make_entity('project', 'My Project')
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)
        self.assertEqual(diagram.family, 'default')
        self.assertEqual(diagram.view, 'pipeline')

    def test_project_run_entity_creation_creates_pipeline_diagram(self):
        entity = self._make_entity('project_run', 'Run 1')
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)

    def test_model_entity_creation_does_not_create_pipeline_diagram(self):
        entity = self._make_entity('model', 'Model A')
        self.assertFalse(entity.anchored_diagrams.filter(view='pipeline').exists())

    def test_signal_is_idempotent(self):
        entity = self._make_entity('project', 'My Project')
        count_before = entity.anchored_diagrams.filter(view='pipeline').count()
        entity.name = 'Updated'
        entity.save()
        self.assertEqual(entity.anchored_diagrams.filter(view='pipeline').count(), count_before)

    def test_pipeline_diagram_has_correct_name_and_anchor(self):
        entity = self._make_entity('project', 'My Special Project')
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)
        self.assertEqual(diagram.anchor, entity)
        self.assertIn('My Special Project', diagram.name)
        self.assertEqual(diagram.family, 'default')
