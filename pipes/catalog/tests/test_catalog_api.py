from django.contrib.auth.models import User
from rest_framework.test import APITestCase
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer, CatalogListSerializer, CatalogDetailSerializer, CatalogGroupSerializer
from pipes.domain.models import Entity, EntityVersion


def make_catalog_item(kind='catalog_model', user=None, name='Test Model', description='A description'):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': description, 'extra': 'field'},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)


def set_curation_status(catalog, item, status):
    """Curation status is per-(catalog, item) — see ADR 0020. Tests that need
    an item visible under curated_only=True must set it explicitly; a freshly
    added item defaults to Uncurated."""
    CatalogCurationItem.objects.update_or_create(
        catalog=catalog, item=item, defaults={'status': status},
    )


class CatalogItemSlimSerializerTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.item = make_catalog_item(user=self.user)

    def test_slim_fields_present(self):
        data = CatalogItemSlimSerializer(self.item).data
        self.assertIn('id', data)
        self.assertIn('kind', data)
        self.assertIn('family', data)
        self.assertIn('name', data)
        self.assertIn('description', data)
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

    def test_detail_fields_present(self):
        data = CatalogDetailSerializer(self.catalog).data
        self.assertIn('id', data)
        self.assertIn('name', data)
        self.assertIn('description', data)
        self.assertIn('is_public', data)
        self.assertIn('created_at', data)
        self.assertIn('item_count', data)
        self.assertIn('groups', data)


from django.contrib.contenttypes.models import ContentType
from rest_framework import status as http_status
from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogGroup


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def bind_user_to_catalog(user, catalog, level=1):
    role = make_role(f'Role{level}', level)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': role},
    )


class CatalogItemListAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u2', password='pass')
        self.catalog = make_catalog('Public Catalog', is_public=True, user=self.user)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)
        set_curation_status(self.catalog, self.item, CatalogCurationItem.Status.CURATED)
        self.url = '/api/catalog/items/'

    def test_authenticated_gets_curated_items(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_unauthenticated_sees_public_catalog_items(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        ids = [i['id'] for i in response.data]
        self.assertIn(self.item.pk, ids)

    def test_filter_by_kind(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?kind=catalog_dataset')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    def test_filter_by_kind_model(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?kind=catalog_model')
        self.assertEqual(len(response.data), 1)

    def test_slim_response_has_no_metadata_by_default(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertNotIn('metadata', response.data[0])

    def test_full_true_includes_metadata(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?full=true')
        self.assertIn('metadata', response.data[0])

    def test_non_admin_cannot_see_uncurated(self):
        uncurated = make_catalog_item(user=self.user, name='Hidden')
        self.catalog.items.add(uncurated)  # defaults to Uncurated
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        ids = [i['id'] for i in response.data]
        self.assertNotIn(uncurated.pk, ids)

    def test_superuser_can_filter_by_status(self):
        su = User.objects.create_superuser(username='su', password='pass', email='su@x.com')
        uncurated = make_catalog_item(user=self.user, name='Hidden')
        self.catalog.items.add(uncurated)  # defaults to Uncurated
        self.client.force_authenticate(user=su)
        response = self.client.get(self.url + '?status=uncurated')
        ids = [i['id'] for i in response.data]
        self.assertIn(uncurated.pk, ids)

    def test_filter_by_family(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?family=nonexistent')
        self.assertEqual(len(response.data), 0)


class CatalogItemDetailAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u3', password='pass')
        self.catalog = make_catalog('Public Catalog', is_public=True, user=self.user)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)
        set_curation_status(self.catalog, self.item, CatalogCurationItem.Status.CURATED)

    def _url(self, pk):
        return f'/api/catalog/items/{pk}/'

    def test_authenticated_can_get_visible_item(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.item.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)

    def test_unauthenticated_can_get_public_item(self):
        response = self.client.get(self._url(self.item.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)

    def test_detail_has_full_metadata(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.item.pk))
        self.assertIn('metadata', response.data)
        self.assertIn('catalogs', response.data)
        self.assertIn('note', response.data)

    def test_returns_404_for_nonexistent(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(99999))
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)
        self.assertIn('error', response.data)
        self.assertIn('message', response.data)

    def test_returns_403_for_inaccessible_item(self):
        private_catalog = make_catalog('Private', is_public=False)
        private_item = make_catalog_item(user=self.user, name='Private Item')
        private_catalog.items.add(private_item)
        other_user = User.objects.create_user(username='other', password='pass')
        self.client.force_authenticate(user=other_user)
        response = self.client.get(self._url(private_item.pk))
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)
        self.assertIn('error', response.data)


class CatalogListAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u4', password='pass')
        self.public_catalog = make_catalog('Public', is_public=True, user=self.user)
        self.private_catalog = make_catalog('Private', is_public=False, user=self.user)

    def test_authenticated_sees_public_catalog(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get('/api/catalogs/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        names = [c['name'] for c in response.data]
        self.assertIn('Public', names)

    def test_authenticated_does_not_see_private_without_binding(self):
        other = User.objects.create_user(username='u4b', password='pass')
        self.client.force_authenticate(user=other)
        response = self.client.get('/api/catalogs/')
        names = [c['name'] for c in response.data]
        self.assertNotIn('Private', names)

    def test_unauthenticated_sees_only_public(self):
        response = self.client.get('/api/catalogs/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        names = [c['name'] for c in response.data]
        self.assertIn('Public', names)
        self.assertNotIn('Private', names)

    def test_bound_user_sees_private(self):
        bind_user_to_catalog(self.user, self.private_catalog, level=1)
        self.client.force_authenticate(user=self.user)
        response = self.client.get('/api/catalogs/')
        names = [c['name'] for c in response.data]
        self.assertIn('Private', names)

    def test_response_has_expected_fields(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get('/api/catalogs/')
        self.assertIn('id', response.data[0])
        self.assertIn('name', response.data[0])
        self.assertIn('is_public', response.data[0])
        self.assertIn('created_at', response.data[0])


class CatalogDetailAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u5', password='pass')
        self.catalog = make_catalog('MyC', is_public=True, user=self.user)

    def test_returns_catalog_metadata_with_item_count_and_groups(self):
        item = make_catalog_item(user=self.user)
        self.catalog.items.add(item)
        CatalogGroup.objects.create(catalog=self.catalog, name='G1', order=0)
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f'/api/catalogs/{self.catalog.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertIn('item_count', response.data)
        self.assertIn('groups', response.data)
        self.assertNotIn('items', response.data)
        self.assertEqual(response.data['item_count'], 1)
        self.assertEqual(len(response.data['groups']), 1)

    def test_returns_404_for_nonexistent(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get('/api/catalogs/99999/')
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)
        self.assertIn('error', response.data)

    def test_returns_403_for_inaccessible_private_catalog(self):
        private = make_catalog('Priv', is_public=False)
        other = User.objects.create_user(username='u5b', password='pass')
        self.client.force_authenticate(user=other)
        response = self.client.get(f'/api/catalogs/{private.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)


class CatalogItemsAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u6', password='pass')
        self.catalog = make_catalog('Public', is_public=True, user=self.user)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)
        set_curation_status(self.catalog, self.item, CatalogCurationItem.Status.CURATED)

    def _url(self, pk):
        return f'/api/catalogs/{pk}/items/'

    def test_returns_catalog_info_and_items(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertIn('items', response.data)
        self.assertNotIn('item_count', response.data)
        self.assertNotIn('groups', response.data)
        self.assertEqual(len(response.data['items']), 1)

    def test_unauthenticated_sees_public_catalog_items(self):
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertIn('items', response.data)

    def test_returns_403_for_inaccessible_catalog(self):
        private = make_catalog('Priv', is_public=False)
        response = self.client.get(self._url(private.pk))
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    def test_returns_404_for_nonexistent_catalog(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(99999))
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

    def test_full_true_returns_full_items(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk) + '?full=true')
        row = response.data['items'][0]
        self.assertIn('metadata', row)
        self.assertNotIn('catalogs', row)

    def test_item_without_group_has_group_null(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertIsNone(response.data['items'][0]['group'])

    def test_item_in_group_has_group_data(self):
        group = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        group.items.add(self.item)
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        g = response.data['items'][0]['group']
        self.assertIsNotNone(g)
        self.assertEqual(g['name'], 'Group A')
        self.assertIn('id', g)
        self.assertIn('order', g)

class AnonymousAccessPermissionTest(APITestCase):
    """Verify anonymous users cannot access non-curated catalog items."""

    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.public_catalog = make_catalog('Public', is_public=True, user=self.owner)
        self.private_catalog = make_catalog('Private', is_public=False, user=self.owner)

        self.curated = make_catalog_item(user=self.owner, name='Curated')
        self.in_curation = make_catalog_item(user=self.owner, name='InCuration')
        self.uncurated = make_catalog_item(user=self.owner, name='Uncurated')
        self.public_catalog.items.add(self.curated, self.in_curation, self.uncurated)
        set_curation_status(self.public_catalog, self.curated, CatalogCurationItem.Status.CURATED)
        set_curation_status(self.public_catalog, self.in_curation, CatalogCurationItem.Status.IN_CURATION)
        # self.uncurated stays at the default Uncurated status.

        self.private_curated = make_catalog_item(user=self.owner, name='PrivCurated')
        self.private_catalog.items.add(self.private_curated)
        set_curation_status(self.private_catalog, self.private_curated, CatalogCurationItem.Status.CURATED)

    # --- /api/catalog/items/<pk>/ ---

    def test_anonymous_can_get_curated_public_item(self):
        response = self.client.get(f'/api/catalog/items/{self.curated.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)

    def test_anonymous_cannot_get_in_curation_item(self):
        response = self.client.get(f'/api/catalog/items/{self.in_curation.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    def test_anonymous_cannot_get_uncurated_item(self):
        response = self.client.get(f'/api/catalog/items/{self.uncurated.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    def test_anonymous_cannot_get_curated_item_in_private_catalog(self):
        response = self.client.get(f'/api/catalog/items/{self.private_curated.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    # --- /api/catalog/items/ ---

    def test_anonymous_list_excludes_in_curation_items(self):
        response = self.client.get('/api/catalog/items/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        ids = [i['id'] for i in response.data]
        self.assertIn(self.curated.pk, ids)
        self.assertNotIn(self.in_curation.pk, ids)
        self.assertNotIn(self.uncurated.pk, ids)

    def test_anonymous_list_excludes_private_catalog_items(self):
        response = self.client.get('/api/catalog/items/')
        ids = [i['id'] for i in response.data]
        self.assertNotIn(self.private_curated.pk, ids)

    # --- /api/catalogs/<pk>/items/ ---

    def test_anonymous_catalog_items_excludes_non_curated(self):
        response = self.client.get(f'/api/catalogs/{self.public_catalog.pk}/items/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        ids = [i['id'] for i in response.data['items']]
        self.assertIn(self.curated.pk, ids)
        self.assertNotIn(self.in_curation.pk, ids)
        self.assertNotIn(self.uncurated.pk, ids)


class CatalogDetailItemGroupFieldTest(APITestCase):
    """Verify the per-item group field in CatalogDetailAPI."""

    def setUp(self):
        self.user = User.objects.create_user(username='u7', password='pass')
        self.catalog = make_catalog('Public', is_public=True, user=self.user)
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)
        self.group.items.add(self.item)
        set_curation_status(self.catalog, self.item, CatalogCurationItem.Status.CURATED)

    def _url(self, pk):
        return f'/api/catalogs/{pk}/items/'

    def test_item_group_field_has_expected_keys(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        g = response.data['items'][0]['group']
        self.assertIn('id', g)
        self.assertIn('name', g)
        self.assertIn('description', g)
        self.assertIn('order', g)
        self.assertEqual(g['name'], 'Group A')

    def test_item_has_family_field(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertIn('family', response.data['items'][0])
