from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError
from django.test import TestCase

from pipes.intake.models import IntakeRecord
from pipes.project.models import Project
from pipes.configloader.models import ConfigRecord


class IntakeRecordTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')
        self.config = ConfigRecord.objects.create(
            name='test config',
            format='TOML',
            created_by=self.user,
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

    def test_create_intake_record(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        record = IntakeRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        self.assertEqual(record.source, self.config)
        self.assertEqual(record.target, self.project)

    def test_target_uniqueness(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        config2 = ConfigRecord.objects.create(name='cfg2', format='JSON', created_by=self.user)
        with self.assertRaises(IntegrityError):
            IntakeRecord.objects.create(
                source_content_type=ct_config,
                source_object_id=config2.pk,
                target_content_type=ct_project,
                target_object_id=self.project.pk,
                created_by=self.user,
            )

    def test_query_what_created_project(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        record = IntakeRecord.objects.get(
            target_content_type=ct_project,
            target_object_id=self.project.pk,
        )
        self.assertEqual(record.source, self.config)

    def test_query_what_did_config_create(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        IntakeRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        records = IntakeRecord.objects.filter(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
        )
        self.assertEqual(records.count(), 1)
        self.assertEqual(records.first().target, self.project)
