# Catalog API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a read-only REST API for the Catalog (ADR 0019) exposing 6 endpoints: catalog list/detail, catalog items/groups (nested), and global item list/detail.

**Architecture:** Six `APIView` subclasses in `pipes/catalog/apis/`, registered under `api/` prefixes in `pipes/catalog/urls.py`. DRF serializers in `pipes/catalog/serializers.py` drive response shaping. All views reuse existing `get_visible_catalogs()` and `get_visible_catalog_items()` helpers for RBAC. Authentication matches all other API views: `APIKeyAuthentication` + `SessionAuthentication`.

**Tech Stack:** Django REST Framework (APIView, Response, status), drf-spectacular (@extend_schema), existing `pipes/catalog/utils.py` helpers, existing `pipes/catalog/models.py` (Catalog, CatalogGroup, CatalogItem).

## Global Constraints

- All API views use `authentication_classes = [APIKeyAuthentication, SessionAuthentication]` and `permission_classes = [IsAuthenticated]`
- Unauthenticated callers get filtered results (public-only), never a 403, on list endpoints
- Error shape: `{"error": "<snake_case_code>", "message": "<human string>"}` with appropriate HTTP status
- No pagination — catalog is expected to remain small
- `?metadata=true` flag in list endpoints returns full `EntityVersion.metadata` per item
- All views annotated with `@extend_schema` (drf-spectacular)
- Tests use `rest_framework.test.APITestCase` and `self.client.force_authenticate()`
- Run tests with: `docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local`

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `pipes/catalog/serializers.py` | All DRF serializers (Catalog, CatalogGroup, CatalogItem slim/full) |
| Create | `pipes/catalog/apis/CatalogListAPI.py` | `GET /api/catalogs/` |
| Create | `pipes/catalog/apis/CatalogDetailAPI.py` | `GET /api/catalogs/<pk>/` |
| Create | `pipes/catalog/apis/CatalogItemsAPI.py` | `GET /api/catalogs/<pk>/items/` |
| Create | `pipes/catalog/apis/CatalogGroupsAPI.py` | `GET /api/catalogs/<pk>/groups/` |
| Create | `pipes/catalog/apis/CatalogItemListAPI.py` | `GET /api/catalog/items/` |
| Create | `pipes/catalog/apis/CatalogItemDetailAPI.py` | `GET /api/catalog/items/<pk>/` |
| Modify | `pipes/catalog/apis/__init__.py` | Export all API classes |
| Modify | `pipes/catalog/urls.py` | Register the 6 new `api/` URL patterns |
| Create | `pipes/catalog/tests/test_catalog_api.py` | All API tests |

---

### Task 1: Serializers

Write the DRF serializers that all API views will use. No views yet — just the data shapes.

**Files:**
- Create: `pipes/catalog/serializers.py`

**Interfaces:**
- Produces:
  - `CatalogGroupSerializer` — fields: `id`, `name`, `description`, `order`
  - `CatalogListSerializer` — fields: `id`, `name`, `description`, `is_public`, `created_at`
  - `CatalogDetailSerializer` — extends list fields with `item_count` (int), `groups` (list of `CatalogGroupSerializer`)
  - `CatalogItemSlimSerializer` — fields: `id`, `kind`, `name`, `description`, `status`, `created_at`
  - `CatalogItemFullSerializer` — extends slim with `note`, `catalogs` (list of `{"id": int, "name": str}`), `metadata` (dict)

- [ ] **Step 1: Write failing test — slim item serializer shape**

```python
# pipes/catalog/tests/test_catalog_api.py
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
```

- [ ] **Step 2: Run test to confirm it fails**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemSlimSerializerTest --settings pipes.settings.local
```

Expected: `ImportError` or `ModuleNotFoundError` — serializers don't exist yet.

- [ ] **Step 3: Write serializers**

```python
# pipes/catalog/serializers.py
from rest_framework import serializers
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


class CatalogGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = CatalogGroup
        fields = ['id', 'name', 'description', 'order']


class CatalogListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at']


class CatalogDetailSerializer(serializers.ModelSerializer):
    groups = CatalogGroupSerializer(many=True, read_only=True)
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at', 'item_count', 'groups']

    def get_item_count(self, obj):
        return obj.items.count()


class _CatalogRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Catalog
        fields = ['id', 'name']


class CatalogItemSlimSerializer(serializers.ModelSerializer):
    kind = serializers.CharField(source='entity.kind')
    name = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()

    class Meta:
        model = CatalogItem
        fields = ['id', 'kind', 'name', 'description', 'status', 'created_at']

    def get_name(self, obj):
        return obj.entity_version.metadata.get('name', '')

    def get_description(self, obj):
        return obj.entity_version.metadata.get('description', '')


class CatalogItemFullSerializer(CatalogItemSlimSerializer):
    catalogs = _CatalogRefSerializer(many=True, read_only=True)
    metadata = serializers.SerializerMethodField()

    class Meta(CatalogItemSlimSerializer.Meta):
        fields = CatalogItemSlimSerializer.Meta.fields + ['note', 'catalogs', 'metadata']

    def get_metadata(self, obj):
        return obj.entity_version.metadata
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemSlimSerializerTest --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/serializers.py pipes/catalog/tests/test_catalog_api.py
git commit -m "feat: add catalog API serializers"
```

---

### Task 2: Global Item List API — `GET /api/catalog/items/`

**Files:**
- Create: `pipes/catalog/apis/CatalogItemListAPI.py`
- Modify: `pipes/catalog/apis/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/tests/test_catalog_api.py`

**Interfaces:**
- Consumes: `CatalogItemSlimSerializer`, `CatalogItemFullSerializer` from Task 1; `get_visible_catalog_items(user, kind, curated_only)` from `pipes/catalog/utils.py`
- Produces: `GET /api/catalog/items/` endpoint (url name: `api_catalog_item_list`)

- [ ] **Step 1: Write failing tests**

Append to `pipes/catalog/tests/test_catalog_api.py`:

```python
from django.contrib.contenttypes.models import ContentType
from rest_framework import status as http_status
from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem, CatalogGroup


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

    def test_metadata_true_includes_metadata(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?metadata=true')
        self.assertIn('metadata', response.data[0])

    def test_non_admin_cannot_see_uncurated(self):
        uncurated = make_catalog_item(status='uncurated', user=self.user, name='Hidden')
        self.catalog.items.add(uncurated)
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        ids = [i['id'] for i in response.data]
        self.assertNotIn(uncurated.pk, ids)

    def test_superuser_can_filter_by_status(self):
        su = User.objects.create_superuser(username='su', password='pass', email='su@x.com')
        uncurated = make_catalog_item(status='uncurated', user=self.user, name='Hidden')
        self.catalog.items.add(uncurated)
        self.client.force_authenticate(user=su)
        response = self.client.get(self.url + '?status=uncurated')
        ids = [i['id'] for i in response.data]
        self.assertIn(uncurated.pk, ids)

    def test_filter_by_family(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url + '?family=nonexistent')
        self.assertEqual(len(response.data), 0)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemListAPITest --settings pipes.settings.local
```

Expected: connection refused / 404 — endpoint doesn't exist yet.

- [ ] **Step 3: Write the API view**

```python
# pipes/catalog/apis/CatalogItemListAPI.py
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer
from pipes.catalog.utils import get_visible_catalog_items


class CatalogItemListAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []  # allow unauthenticated — visibility filtered in queryset

    @extend_schema(
        parameters=[
            OpenApiParameter('kind', OpenApiTypes.STR, description='Filter by entity kind (catalog_model, catalog_dataset)'),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status — admin-only for non-curated values'),
            OpenApiParameter('family', OpenApiTypes.STR, description='Filter by entity family slug'),
            OpenApiParameter('metadata', OpenApiTypes.BOOL, description='Include full EntityVersion.metadata in each item'),
        ],
        responses={200: CatalogItemSlimSerializer(many=True)},
        summary='List all visible catalog items',
    )
    def get(self, request):
        user = request.user
        kind = request.query_params.get('kind')
        status_filter = request.query_params.get('status')
        family = request.query_params.get('family')
        include_metadata = request.query_params.get('metadata', '').lower() == 'true'

        # Non-admins always see curated only; status param only works for superusers
        curated_only = True
        if status_filter and getattr(user, 'is_superuser', False):
            curated_only = False

        kinds = ['catalog_model', 'catalog_dataset']
        if kind in kinds:
            kinds = [kind]

        items = []
        for k in kinds:
            qs = get_visible_catalog_items(user, k, curated_only=curated_only)
            if status_filter and user.is_superuser:
                qs = qs.filter(status=status_filter)
            if family:
                qs = qs.filter(entity__family=family)
            qs = qs.select_related('entity', 'entity_version')
            items.extend(qs)

        serializer_class = CatalogItemFullSerializer if include_metadata else CatalogItemSlimSerializer
        return Response(serializer_class(items, many=True).data)
```

- [ ] **Step 4: Update `__init__.py`**

```python
# pipes/catalog/apis/__init__.py
from .CatalogItemListAPI import CatalogItemListAPI
```

- [ ] **Step 5: Register URL in `pipes/catalog/urls.py`**

Add import at top of existing imports block:
```python
from .apis import CatalogItemListAPI
```

Add to `urlpatterns` list (before existing web patterns):
```python
path('api/catalog/items/', CatalogItemListAPI.as_view(), name='api_catalog_item_list'),
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemListAPITest --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/apis/CatalogItemListAPI.py pipes/catalog/apis/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_api.py
git commit -m "feat: add GET /api/catalog/items/ endpoint"
```

---

### Task 3: Global Item Detail API — `GET /api/catalog/items/<pk>/`

**Files:**
- Create: `pipes/catalog/apis/CatalogItemDetailAPI.py`
- Modify: `pipes/catalog/apis/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/tests/test_catalog_api.py`

**Interfaces:**
- Consumes: `CatalogItemFullSerializer` from Task 1; `get_visible_catalog_items(user, kind, curated_only)` from utils
- Produces: `GET /api/catalog/items/<pk>/` (url name: `api_catalog_item_detail`)

- [ ] **Step 1: Write failing tests**

Append to `pipes/catalog/tests/test_catalog_api.py`:

```python
class CatalogItemDetailAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u3', password='pass')
        self.catalog = make_catalog('Public Catalog', is_public=True, user=self.user)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)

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
```

- [ ] **Step 2: Run to confirm failure**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemDetailAPITest --settings pipes.settings.local
```

Expected: 404 — endpoint doesn't exist.

- [ ] **Step 3: Write the view**

```python
# pipes/catalog/apis/CatalogItemDetailAPI.py
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import CatalogItem
from pipes.catalog.serializers import CatalogItemFullSerializer
from pipes.catalog.utils import get_visible_catalog_items


class CatalogItemDetailAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        responses={200: CatalogItemFullSerializer, 403: None, 404: None},
        summary='Retrieve a catalog item with full metadata',
    )
    def get(self, request, pk):
        try:
            item = CatalogItem.objects.select_related('entity', 'entity_version').get(pk=pk)
        except CatalogItem.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'CatalogItem with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        visible_qs = get_visible_catalog_items(user, item.entity.kind, curated_only=not getattr(user, 'is_superuser', False))
        if not visible_qs.filter(pk=item.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog item.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(CatalogItemFullSerializer(item).data)
```

- [ ] **Step 4: Update `__init__.py`**

```python
# pipes/catalog/apis/__init__.py
from .CatalogItemListAPI import CatalogItemListAPI
from .CatalogItemDetailAPI import CatalogItemDetailAPI
```

- [ ] **Step 5: Register URL**

Add import:
```python
from .apis import CatalogItemListAPI, CatalogItemDetailAPI
```

Add to `urlpatterns`:
```python
path('api/catalog/items/<int:pk>/', CatalogItemDetailAPI.as_view(), name='api_catalog_item_detail'),
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemDetailAPITest --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/apis/CatalogItemDetailAPI.py pipes/catalog/apis/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_api.py
git commit -m "feat: add GET /api/catalog/items/<pk>/ endpoint"
```

---

### Task 4: Catalog List and Detail APIs — `GET /api/catalogs/` and `GET /api/catalogs/<pk>/`

**Files:**
- Create: `pipes/catalog/apis/CatalogListAPI.py`
- Create: `pipes/catalog/apis/CatalogDetailAPI.py`
- Modify: `pipes/catalog/apis/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/tests/test_catalog_api.py`

**Interfaces:**
- Consumes: `CatalogListSerializer`, `CatalogDetailSerializer` from Task 1; `get_visible_catalogs(user)` from utils
- Produces: `GET /api/catalogs/` (name: `api_catalog_list`), `GET /api/catalogs/<pk>/` (name: `api_catalog_detail`)

- [ ] **Step 1: Write failing tests**

Append to `pipes/catalog/tests/test_catalog_api.py`:

```python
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

    def test_returns_catalog_detail(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f'/api/catalogs/{self.catalog.pk}/')
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertIn('item_count', response.data)
        self.assertIn('groups', response.data)

    def test_item_count_correct(self):
        item = make_catalog_item(user=self.user)
        self.catalog.items.add(item)
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f'/api/catalogs/{self.catalog.pk}/')
        self.assertEqual(response.data['item_count'], 1)

    def test_groups_included(self):
        CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.client.force_authenticate(user=self.user)
        response = self.client.get(f'/api/catalogs/{self.catalog.pk}/')
        group_names = [g['name'] for g in response.data['groups']]
        self.assertIn('Group A', group_names)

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
```

- [ ] **Step 2: Run to confirm failure**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogListAPITest pipes.catalog.tests.test_catalog_api.CatalogDetailAPITest --settings pipes.settings.local
```

Expected: 404 — endpoints don't exist.

- [ ] **Step 3: Write `CatalogListAPI`**

```python
# pipes/catalog/apis/CatalogListAPI.py
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.serializers import CatalogListSerializer
from pipes.catalog.utils import get_visible_catalogs


class CatalogListAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        responses={200: CatalogListSerializer(many=True)},
        summary='List catalogs visible to the caller',
    )
    def get(self, request):
        catalogs = get_visible_catalogs(request.user)
        return Response(CatalogListSerializer(catalogs, many=True).data)
```

- [ ] **Step 4: Write `CatalogDetailAPI`**

```python
# pipes/catalog/apis/CatalogDetailAPI.py
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogDetailSerializer
from pipes.catalog.utils import get_visible_catalogs


class CatalogDetailAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        responses={200: CatalogDetailSerializer, 403: None, 404: None},
        summary='Retrieve a catalog by id',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.prefetch_related('groups').get(pk=pk)
        except Catalog.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'Catalog with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not get_visible_catalogs(request.user).filter(pk=catalog.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(CatalogDetailSerializer(catalog).data)
```

- [ ] **Step 5: Update `__init__.py`**

```python
# pipes/catalog/apis/__init__.py
from .CatalogItemListAPI import CatalogItemListAPI
from .CatalogItemDetailAPI import CatalogItemDetailAPI
from .CatalogListAPI import CatalogListAPI
from .CatalogDetailAPI import CatalogDetailAPI
```

- [ ] **Step 6: Register URLs**

Add imports:
```python
from .apis import CatalogItemListAPI, CatalogItemDetailAPI, CatalogListAPI, CatalogDetailAPI
```

Add to `urlpatterns`:
```python
path('api/catalogs/', CatalogListAPI.as_view(), name='api_catalog_list'),
path('api/catalogs/<int:pk>/', CatalogDetailAPI.as_view(), name='api_catalog_detail'),
```

- [ ] **Step 7: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogListAPITest pipes.catalog.tests.test_catalog_api.CatalogDetailAPITest --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/apis/CatalogListAPI.py pipes/catalog/apis/CatalogDetailAPI.py pipes/catalog/apis/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_api.py
git commit -m "feat: add GET /api/catalogs/ and /api/catalogs/<pk>/ endpoints"
```

---

### Task 5: Nested Items and Groups APIs — `GET /api/catalogs/<pk>/items/` and `GET /api/catalogs/<pk>/groups/`

**Files:**
- Create: `pipes/catalog/apis/CatalogItemsAPI.py`
- Create: `pipes/catalog/apis/CatalogGroupsAPI.py`
- Modify: `pipes/catalog/apis/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/tests/test_catalog_api.py`

**Interfaces:**
- Consumes: `CatalogItemSlimSerializer`, `CatalogItemFullSerializer`, `CatalogGroupSerializer` from Task 1; `get_visible_catalogs(user)`, `get_visible_catalog_items(user, kind, curated_only)` from utils
- Produces: `GET /api/catalogs/<pk>/items/` (name: `api_catalog_items`), `GET /api/catalogs/<pk>/groups/` (name: `api_catalog_groups`)

- [ ] **Step 1: Write failing tests**

Append to `pipes/catalog/tests/test_catalog_api.py`:

```python
class CatalogItemsAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u6', password='pass')
        self.catalog = make_catalog('Public', is_public=True, user=self.user)
        self.item = make_catalog_item(user=self.user)
        self.catalog.items.add(self.item)

    def _url(self, pk):
        return f'/api/catalogs/{pk}/items/'

    def test_returns_items_in_catalog(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_unauthenticated_sees_public_catalog_items(self):
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)

    def test_returns_403_for_inaccessible_catalog(self):
        private = make_catalog('Priv', is_public=False)
        response = self.client.get(self._url(private.pk))
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    def test_returns_404_for_nonexistent_catalog(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(99999))
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

    def test_metadata_true_returns_full_items(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk) + '?metadata=true')
        self.assertIn('metadata', response.data[0])

    def test_kind_filter_returns_empty_for_wrong_kind(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk) + '?kind=catalog_dataset')
        self.assertEqual(len(response.data), 0)


class CatalogGroupsAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u7', password='pass')
        self.catalog = make_catalog('Public', is_public=True, user=self.user)
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)

    def _url(self, pk):
        return f'/api/catalogs/{pk}/groups/'

    def test_returns_groups(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['name'], 'Group A')

    def test_returns_403_for_inaccessible_catalog(self):
        private = make_catalog('Priv', is_public=False)
        response = self.client.get(self._url(private.pk))
        self.assertEqual(response.status_code, http_status.HTTP_403_FORBIDDEN)

    def test_returns_404_for_nonexistent_catalog(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(99999))
        self.assertEqual(response.status_code, http_status.HTTP_404_NOT_FOUND)

    def test_group_has_expected_fields(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self._url(self.catalog.pk))
        g = response.data[0]
        self.assertIn('id', g)
        self.assertIn('name', g)
        self.assertIn('description', g)
        self.assertIn('order', g)
```

- [ ] **Step 2: Run to confirm failure**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api.CatalogItemsAPITest pipes.catalog.tests.test_catalog_api.CatalogGroupsAPITest --settings pipes.settings.local
```

Expected: 404 — endpoints don't exist.

- [ ] **Step 3: Write `CatalogItemsAPI`**

```python
# pipes/catalog/apis/CatalogItemsAPI.py
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer
from pipes.catalog.utils import get_visible_catalog_items, get_visible_catalogs


class CatalogItemsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        parameters=[
            OpenApiParameter('kind', OpenApiTypes.STR, description='Filter by entity kind'),
            OpenApiParameter('metadata', OpenApiTypes.BOOL, description='Include full metadata'),
        ],
        responses={200: CatalogItemSlimSerializer(many=True), 403: None, 404: None},
        summary='List items within a specific catalog',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.get(pk=pk)
        except Catalog.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'Catalog with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        if not get_visible_catalogs(user).filter(pk=catalog.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        kind = request.query_params.get('kind')
        include_metadata = request.query_params.get('metadata', '').lower() == 'true'
        curated_only = not getattr(user, 'is_superuser', False)

        kinds = ['catalog_model', 'catalog_dataset']
        if kind in kinds:
            kinds = [kind]

        items = []
        for k in kinds:
            qs = get_visible_catalog_items(user, k, curated_only=curated_only)
            qs = qs.filter(catalogs=catalog).select_related('entity', 'entity_version')
            items.extend(qs)

        serializer_class = CatalogItemFullSerializer if include_metadata else CatalogItemSlimSerializer
        return Response(serializer_class(items, many=True).data)
```

- [ ] **Step 4: Write `CatalogGroupsAPI`**

```python
# pipes/catalog/apis/CatalogGroupsAPI.py
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogGroupSerializer
from pipes.catalog.utils import get_visible_catalogs


class CatalogGroupsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        responses={200: CatalogGroupSerializer(many=True), 403: None, 404: None},
        summary='List groups within a specific catalog',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.get(pk=pk)
        except Catalog.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'Catalog with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not get_visible_catalogs(request.user).filter(pk=catalog.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        groups = catalog.groups.order_by('order', 'name')
        return Response(CatalogGroupSerializer(groups, many=True).data)
```

- [ ] **Step 5: Update `__init__.py`**

```python
# pipes/catalog/apis/__init__.py
from .CatalogItemListAPI import CatalogItemListAPI
from .CatalogItemDetailAPI import CatalogItemDetailAPI
from .CatalogListAPI import CatalogListAPI
from .CatalogDetailAPI import CatalogDetailAPI
from .CatalogItemsAPI import CatalogItemsAPI
from .CatalogGroupsAPI import CatalogGroupsAPI
```

- [ ] **Step 6: Register URLs**

Update imports:
```python
from .apis import (
    CatalogItemListAPI, CatalogItemDetailAPI,
    CatalogListAPI, CatalogDetailAPI,
    CatalogItemsAPI, CatalogGroupsAPI,
)
```

Add to `urlpatterns`:
```python
path('api/catalogs/<int:pk>/items/', CatalogItemsAPI.as_view(), name='api_catalog_items'),
path('api/catalogs/<int:pk>/groups/', CatalogGroupsAPI.as_view(), name='api_catalog_groups'),
```

- [ ] **Step 7: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_api --settings pipes.settings.local
```

Expected: all tests in the file pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/apis/CatalogItemsAPI.py pipes/catalog/apis/CatalogGroupsAPI.py pipes/catalog/apis/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_api.py
git commit -m "feat: add GET /api/catalogs/<pk>/items/ and /groups/ endpoints"
```

---

### Task 6: Smoke-test OpenAPI schema and run full suite

Verify all 6 endpoints appear correctly in the drf-spectacular schema and confirm no regressions in other catalog tests.

**Files:**
- No new files

- [ ] **Step 1: Run the full catalog test suite**

```bash
docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local
```

Expected: all tests pass (existing view tests + new API tests).

- [ ] **Step 2: Fetch the OpenAPI schema**

```bash
docker compose exec app python manage.py spectacular --file /tmp/schema.yaml --settings pipes.settings.local && grep -A3 '/api/catalog' /tmp/schema.yaml | head -60
```

Expected: all 6 API paths appear in the schema with their summaries.

- [ ] **Step 3: Commit if any fixes were needed**

```bash
git add -p
git commit -m "fix: address any issues found during smoke test"
```

Only commit if there were actual fixes — skip this step if everything was clean.
