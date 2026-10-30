from django.contrib.auth.models import User
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from pipes.access.models import AccessRole
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity


class ConfigDeletionBlockTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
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
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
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

    def test_deleting_one_of_two_non_project_entities_does_not_write_note(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity1 = Entity.objects.create(family='default', kind='model', name='M1')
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


class ProjectDeletionNoteSignalTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='siguser', password='pass')
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def _make_project_with_config(self):
        from pipes.domain.models import Entity, EntityVersion, EntityRelationship
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        project = Entity.objects.create(family='default', kind='project', name='proj', created_by=self.user)
        EntityVersion.objects.create(entity=project, version=1, is_current=True,
            metadata={'name': 'proj', 'owner': {'email': 'a@b.com', 'first_name': 'A', 'last_name': 'B'},
                      'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31'})
        run = Entity.objects.create(family='default', kind='project_run', name='run1', created_by=self.user)
        EntityVersion.objects.create(entity=run, version=1, is_current=True,
            metadata={'name': 'run1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-06-30'})
        EntityRelationship.objects.create(source=project, target=run, label='runs', created_by=self.user)
        config.entities.add(project)
        config.entities.add(run)
        return config, project, run

    def _delete_project_subgraph(self, project):
        """Delete a project subgraph the same way the delete view will: relationships first, then entities."""
        from pipes.domain.models import EntityRelationship
        EntityRelationship.objects.filter(source=project).delete()
        EntityRelationship.objects.filter(target=project).delete()
        project.delete()

    def test_project_delete_writes_note_immediately(self):
        config, project, run = self._make_project_with_config()
        self.assertIsNone(config.note)
        self._delete_project_subgraph(project)
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('proj', config.note)

    def test_project_delete_note_contains_name_and_date(self):
        config, project, run = self._make_project_with_config()
        self._delete_project_subgraph(project)
        config.refresh_from_db()
        self.assertIn('proj', config.note)
        self.assertIn(str(timezone.now().date()), config.note)
