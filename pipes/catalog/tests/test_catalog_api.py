from django.contrib.auth.models import User
from rest_framework.test import APITestCase
from pipes.catalog.models import Catalog, CatalogItem
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer, CatalogListSerializer, CatalogDetailSerializer, CatalogGroupSerializer
from pipes.domain.models import Entity, EntityVersion


def make_catalog_item(kind='catalog_model', status='curated', user=None, name='Test Model', description='A description'):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': description, 'extra': 'field'},
    )
    return CatalogItem.objects.create(
        entity=e, entity_version=ev, status=status, created_by=user,
    )


class CatalogItemSlimSerializerTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.item = make_catalog_item(user=self.user)

    def test_slim_fields_present(self):
        data = CatalogItemSlimSerializer(self.item).data
        self.assertIn('id', data)
        self.assertIn('kind', data)
        self.assertIn('name', data)
        self.assertIn('description', data)
        self.assertIn('status', data)
        self.assertIn('created_at', data)

    def test_slim_no_metadata(self):
        data = CatalogItemSlimSerializer(self.item).data
        self.assertNotIn('metadata', data)

    def test_slim_name_from_metadata(self):
        data = CatalogItemSlimSerializer(self.item).data
        self.assertEqual(data['name'], 'Test Model')

    def test_slim_kind_from_entity(self):
        data = CatalogItemSlimSerializer(self.item).data
        self.assertEqual(data['kind'], 'catalog_model')

    def test_full_has_metadata(self):
        data = CatalogItemFullSerializer(self.item).data
        self.assertIn('metadata', data)
        self.assertEqual(data['metadata']['extra'], 'field')

    def test_full_has_note_and_catalogs(self):
        catalog = Catalog.objects.create(name='My Catalog', created_by=self.user)
        catalog.items.add(self.item)
        data = CatalogItemFullSerializer(self.item).data
        self.assertIn('note', data)
        self.assertIn('catalogs', data)
        self.assertEqual(len(data['catalogs']), 1)
        self.assertIsInstance(data['catalogs'][0]['id'], int)
        self.assertIsInstance(data['catalogs'][0]['name'], str)


class CatalogGroupSerializerTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u2', password='pass')
        self.catalog = Catalog.objects.create(name='Test Catalog', created_by=self.user)
        from pipes.catalog.models import CatalogGroup
        self.group = CatalogGroup.objects.create(
            catalog=self.catalog, name='Group A', description='desc', order=1,
        )

    def test_fields_present(self):
        data = CatalogGroupSerializer(self.group).data
        self.assertIn('id', data)
        self.assertIn('name', data)
        self.assertIn('description', data)
        self.assertIn('order', data)

    def test_field_values(self):
        data = CatalogGroupSerializer(self.group).data
        self.assertEqual(data['name'], 'Group A')
        self.assertEqual(data['description'], 'desc')
        self.assertEqual(data['order'], 1)


class CatalogListSerializerTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u3', password='pass')
        self.catalog = Catalog.objects.create(
            name='List Catalog', description='listed', is_public=True, created_by=self.user,
        )

    def test_fields_present(self):
        data = CatalogListSerializer(self.catalog).data
        self.assertIn('id', data)
        self.assertIn('name', data)
        self.assertIn('description', data)
        self.assertIn('is_public', data)
        self.assertIn('created_at', data)

    def test_field_values(self):
        data = CatalogListSerializer(self.catalog).data
        self.assertEqual(data['name'], 'List Catalog')
        self.assertEqual(data['description'], 'listed')
        self.assertTrue(data['is_public'])


class CatalogDetailSerializerTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u4', password='pass')
        self.catalog = Catalog.objects.create(name='Detail Catalog', created_by=self.user)
        from pipes.catalog.models import CatalogGroup
        self.group = CatalogGroup.objects.create(
            catalog=self.catalog, name='G1', description='g-desc', order=2,
        )
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)

    def test_item_count(self):
        data = CatalogDetailSerializer(self.catalog).data
        self.assertEqual(data['item_count'], 1)

    def test_item_count_zero(self):
        from pipes.catalog.models import Catalog as C
        empty = C.objects.create(name='Empty', created_by=self.user)
        data = CatalogDetailSerializer(empty).data
        self.assertEqual(data['item_count'], 0)

    def test_groups_list_shape(self):
        data = CatalogDetailSerializer(self.catalog).data
        self.assertIn('groups', data)
        self.assertEqual(len(data['groups']), 1)
        g = data['groups'][0]
        self.assertIn('id', g)
        self.assertIn('name', g)
        self.assertIn('description', g)
        self.assertIn('order', g)
        self.assertEqual(g['name'], 'G1')
