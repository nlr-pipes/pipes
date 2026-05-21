from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity
from pipes.origins.models import OriginRecord


class OriginRecordTargetEntityTest(TestCase):
    def test_target_entity_field_exists(self):
        config = ConfigRecord.objects.create(name='cfg-1', format='TOML')
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=entity,
        )
        self.assertEqual(record.target_entity, entity)

    def test_target_entity_set_null_on_entity_delete(self):
        config = ConfigRecord.objects.create(name='cfg-2', format='TOML')
        entity = Entity.objects.create(family='default', kind='project', name='Proj2')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=entity,
        )
        # Entity has no relationships or catalog entries, so delete is allowed
        entity.delete()
        record.refresh_from_db()
        self.assertIsNone(record.target_entity)

    def test_target_entity_nullable(self):
        config = ConfigRecord.objects.create(name='cfg-3', format='TOML')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=None,
        )
        self.assertIsNone(record.target_entity)
