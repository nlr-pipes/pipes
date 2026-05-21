from django.contrib.auth.models import User
from django.test import TestCase

from pipes.domain.models import Entity, EntityVersion


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


class EntityModelTest(TestCase):
    def test_entity_creation(self):
        user = make_user('alice')
        entity = Entity.objects.create(
            family='default', kind='project', name='My Project', created_by=user
        )
        self.assertEqual(entity.family, 'default')
        self.assertEqual(entity.kind, 'project')
        self.assertEqual(entity.name, 'My Project')
        self.assertEqual(entity.created_by, user)

    def test_entity_str(self):
        entity = Entity.objects.create(family='default', kind='project', name='Proj A')
        self.assertEqual(str(entity), 'default/project: Proj A')

    def test_current_version_none_when_no_versions(self):
        entity = Entity.objects.create(family='default', kind='project', name='Proj A')
        self.assertIsNone(entity.current_version)

    def test_family_kind_index_exists(self):
        index_names = [i.name for i in Entity._meta.indexes]
        self.assertTrue(any('family' in n and 'kind' in n for n in index_names))


class EntityVersionModelTest(TestCase):
    def setUp(self):
        self.entity = Entity.objects.create(
            family='default', kind='project', name='Proj A'
        )

    def test_entity_version_creation(self):
        ev = EntityVersion.objects.create(
            entity=self.entity,
            version=1,
            schema_version='v1',
            metadata={'name': 'Proj A', 'description': 'First version'},
            is_current=True,
        )
        self.assertEqual(ev.entity, self.entity)
        self.assertEqual(ev.version, 1)
        self.assertTrue(ev.is_current)
        self.assertEqual(ev.schema_version, 'v1')

    def test_entity_current_version_property(self):
        EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'v1'}, is_current=False
        )
        current = EntityVersion.objects.create(
            entity=self.entity, version=2, metadata={'name': 'v2'}, is_current=True
        )
        self.assertEqual(self.entity.current_version, current)

    def test_entity_version_unique_together(self):
        EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'v1'}, is_current=True
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            EntityVersion.objects.create(
                entity=self.entity, version=1, metadata={'name': 'dup'}, is_current=False
            )

    def test_entity_version_str(self):
        ev = EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'Proj A'}, is_current=True
        )
        self.assertIn('v1', str(ev))
