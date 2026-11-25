from django.contrib.auth.models import User
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from pipes.access.models import AccessRole
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class DiagramDeletionBlockTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_submitted_diagram_with_entities_cannot_be_deleted(self):
        diagram = DiagramRecord.objects.create(
            name='diag', created_by=self.user,
            status=DiagramRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        diagram.entities.add(entity)
        with self.assertRaises(ProtectedError):
            diagram.delete()

    def test_submitted_diagram_with_note_and_empty_entities_can_be_deleted(self):
        diagram = DiagramRecord.objects.create(
            name='diag', created_by=self.user,
            status=DiagramRecord.Status.SUBMITTED,
            note='All ingested entities deleted on 2026-05-21',
        )
        diagram.delete()
        self.assertFalse(DiagramRecord.objects.filter(pk=diagram.pk).exists())

    def test_draft_diagram_can_always_be_deleted(self):
        diagram = DiagramRecord.objects.create(
            name='diag', created_by=self.user,
            status=DiagramRecord.Status.DRAFT,
        )
        diagram.delete()
        self.assertFalse(DiagramRecord.objects.filter(pk=diagram.pk).exists())


class EntityDeletionNoteOnDiagramTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_deleting_last_entity_writes_note_on_submitted_diagram(self):
        diagram = DiagramRecord.objects.create(
            name='diag', created_by=self.user,
            status=DiagramRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        diagram.entities.add(entity)
        entity.delete()
        diagram.refresh_from_db()
        self.assertIsNotNone(diagram.note)
        self.assertIn('deleted', diagram.note)

    def test_deleting_one_of_two_entities_does_not_write_note(self):
        diagram = DiagramRecord.objects.create(
            name='diag', created_by=self.user,
            status=DiagramRecord.Status.SUBMITTED,
        )
        entity1 = Entity.objects.create(family='default', kind='project', name='P1')
        entity2 = Entity.objects.create(family='default', kind='project_run', name='P2')
        diagram.entities.add(entity1, entity2)
        entity1.delete()
        diagram.refresh_from_db()
        self.assertIsNone(diagram.note)
