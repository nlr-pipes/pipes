from django.contrib.auth.models import User
from django.test import TestCase

from pipes.domain.models import Entity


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
