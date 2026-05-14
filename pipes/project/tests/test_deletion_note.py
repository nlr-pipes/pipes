from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.configloader.models import ConfigRecord
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project



class ProjectDeletionNoteTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')
        self.config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        self.project = Project.objects.create(
            metadata={
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )

    def test_deleting_project_writes_note_on_config_record(self):
        self.project.delete()
        self.config.refresh_from_db()
        self.assertIsNotNone(self.config.note)
        self.assertIn('proj1', self.config.note)

    def test_config_record_without_intake_record_unaffected_by_other_project_deletion(self):
        config2 = ConfigRecord.objects.create(name='cfg2', format='JSON', created_by=self.user)
        project2 = Project.objects.create(
            metadata={
                'name': 'proj2',
                'title': 'Project Two',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )
        project2.delete()
        config2.refresh_from_db()
        self.assertIsNone(config2.note)


class DeletionBlockingTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester2', password='pass')
        self.config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        self.project = Project.objects.create(
            metadata={
                'name': 'proj1', 'title': 'T',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config, source_object_id=self.config.pk,
            target_content_type=ct_project, target_object_id=self.project.pk,
            created_by=self.user,
        )

    def test_deleting_submitted_config_with_live_intake_record_raises_protected_error(self):
        from django.db.models.deletion import ProtectedError
        with self.assertRaises(ProtectedError):
            self.config.delete()

    def test_draft_config_can_be_deleted(self):
        draft = ConfigRecord.objects.create(
            name='draft', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.DRAFT,
        )
        draft.delete()
        self.assertFalse(ConfigRecord.objects.filter(pk=draft.pk).exists())

    def test_submitted_config_with_note_set_can_be_deleted(self):
        self.project.delete()  # This writes the note
        self.config.refresh_from_db()
        self.assertIsNotNone(self.config.note)
        self.config.delete()  # Should NOT raise
        self.assertFalse(ConfigRecord.objects.filter(pk=self.config.pk).exists())
