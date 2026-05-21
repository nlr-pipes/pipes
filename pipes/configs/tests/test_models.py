from django.contrib.auth.models import User
from django.test import TestCase

from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity


class ConfigRecordEntitiesTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_entities_m2m_field_exists_and_starts_empty(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
        )
        self.assertEqual(config.entities.count(), 0)

    def test_can_add_entity_to_config(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        self.assertIn(entity, config.entities.all())

    def test_reverse_relation_config_records_on_entity(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
        )
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        self.assertIn(config, entity.config_records.all())
