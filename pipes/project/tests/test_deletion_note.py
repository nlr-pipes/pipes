from django.contrib.auth.models import User
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from pipes.access.models import AccessRole
from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity


class ConfigDeletionNoteViaEntityDeleteTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_deleting_entity_writes_note_on_submitted_config_when_it_was_last(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('deleted', config.note)

    def test_submitted_config_with_live_entities_cannot_be_deleted(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        with self.assertRaises(ProtectedError):
            config.delete()

    def test_submitted_config_deletable_after_all_entities_removed(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        config.delete()
        self.assertFalse(ConfigRecord.objects.filter(pk=config.pk).exists())
