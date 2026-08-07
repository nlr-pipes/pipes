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
        data = CatalogItemFullSerializer(self.item).data
        self.assertIn('note', data)
        self.assertIn('catalogs', data)
