from django.contrib.auth.models import User
from django.test import TestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.diagrambuilder.models import DiagramRecord


class ConfigRecordRBACTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        self.user = User.objects.create_user(username='creator', password='pass')

    def test_creating_config_record_auto_creates_admin_binding(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = UserResourceBinding.objects.filter(
            user=self.user,
            content_type=ct,
            object_id=record.pk,
        ).first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.name, 'Admin')

    def test_creating_config_record_without_user_does_not_crash(self):
        record = ConfigRecord.objects.create(name='anon', format='TOML', created_by=None)
        self.assertIsNotNone(record.pk)

    def test_creating_diagram_record_auto_creates_admin_binding(self):
        record = DiagramRecord.objects.create(name='diag', created_by=self.user)
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(DiagramRecord)
        binding = UserResourceBinding.objects.filter(
            user=self.user,
            content_type=ct,
            object_id=record.pk,
        ).first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.name, 'Admin')
