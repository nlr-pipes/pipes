from django.test import TestCase

from pipes.configs.models import ConfigRecord


class ConfigRecordFamilyTest(TestCase):
    def test_family_field_exists(self):
        record = ConfigRecord.objects.create(
            name='test-config',
            format='TOML',
            family='default',
        )
        self.assertEqual(record.family, 'default')

    def test_family_defaults_to_default(self):
        record = ConfigRecord.objects.create(name='test-config-2', format='TOML')
        self.assertEqual(record.family, 'default')
