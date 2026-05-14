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
