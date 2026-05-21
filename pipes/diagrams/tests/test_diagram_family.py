from django.test import TestCase

from pipes.diagrams.models import DiagramRecord
from pipes.domain.models import Entity


class DiagramRecordFamilyTest(TestCase):
    def test_family_field_exists(self):
        diagram = DiagramRecord.objects.create(name='Diagram A', family='default')
        self.assertEqual(diagram.family, 'default')

    def test_entities_m2m_exists(self):
        diagram = DiagramRecord.objects.create(name='Diagram B', family='default')
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        diagram.entities.add(entity)
        self.assertIn(entity, diagram.entities.all())

    def test_entities_m2m_remove(self):
        diagram = DiagramRecord.objects.create(name='Diagram C', family='default')
        entity = Entity.objects.create(family='default', kind='project', name='Proj2')
        diagram.entities.add(entity)
        diagram.entities.remove(entity)
        self.assertNotIn(entity, diagram.entities.all())
