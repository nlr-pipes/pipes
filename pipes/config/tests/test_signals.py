from django.contrib.auth.models import User
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from pipes.access.models import AccessRole
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity


class ConfigDeletionBlockTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_submitted_config_with_entities_cannot_be_deleted(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        with self.assertRaises(ProtectedError):
            config.delete()

    def test_submitted_config_with_note_and_empty_entities_can_be_deleted(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
            note='All ingested entities deleted on 2026-05-21',
        )
        config.delete()
        self.assertFalse(ConfigRecord.objects.filter(pk=config.pk).exists())

    def test_draft_config_can_always_be_deleted(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.DRAFT,
        )
        config.delete()
        self.assertFalse(ConfigRecord.objects.filter(pk=config.pk).exists())


class EntityDeletionNoteOnConfigTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_deleting_last_entity_writes_note_on_submitted_config(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('deleted', config.note)

    def test_deleting_one_of_two_entities_does_not_write_note(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity1 = Entity.objects.create(family='default', kind='project', name='P1')
        entity2 = Entity.objects.create(family='default', kind='project_run', name='P2')
        config.entities.add(entity1, entity2)
        entity1.delete()
        config.refresh_from_db()
        self.assertIsNone(config.note)

    def test_deleting_entity_on_draft_config_does_not_write_note(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.DRAFT,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        self.assertIsNone(config.note)
