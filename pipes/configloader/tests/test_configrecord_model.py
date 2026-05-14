from django.contrib.auth.models import User
from django.test import TestCase

from pipes.configloader.models import ConfigRecord


class ConfigRecordStatusTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_default_status_is_draft(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        self.assertEqual(record.status, ConfigRecord.Status.DRAFT)

    def test_note_field_is_nullable(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        self.assertIsNone(record.note)

    def test_note_can_be_set(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            note="Ingested project 'P-001' deleted on 2026-05-13",
        )
        self.assertIsNotNone(record.note)

    def test_status_choices(self):
        self.assertEqual(ConfigRecord.Status.DRAFT, 'DRAFT')
        self.assertEqual(ConfigRecord.Status.SUBMITTED, 'SUBMITTED')

    def test_submitted_status_can_be_set(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        record.status = ConfigRecord.Status.SUBMITTED
        record.save()
        record.refresh_from_db()
        self.assertEqual(record.status, ConfigRecord.Status.SUBMITTED)
