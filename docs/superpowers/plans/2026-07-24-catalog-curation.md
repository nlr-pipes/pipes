# Catalog Curation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a three-state curation lifecycle (`uncurated` → `in_curation` → `curated`) to `CatalogItem`, hide non-curated items from non-admin users, and provide a dedicated admin edit page for metadata correction and status change.

**Architecture:** `CatalogItem.status` field carries the lifecycle state with `uncurated` as the ingestion default. `get_visible_catalog_items()` gains a `curated_only` parameter that calling views pass based on their locally-computed `is_admin` flag. A new `CatalogItemEditView` handles both metadata (`EntityVersion.metadata` in-place update) and status changes in a single POST.

**Tech Stack:** Django class-based views, Django ORM, Django templates (Bootstrap 5 + Font Awesome), Django migrations, Django test framework (run via `docker compose exec app python manage.py test --settings pipes.settings.local`)

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Never use `.venv` or `pyenv` environments
- Status choices: `uncurated` / `in_curation` / `curated` (DB values); `Uncurated` / `In Curation` / `Curated` (display labels)
- Status badge colors: `uncurated` = grey (`#626D72`), `in_curation` = blue (`#0079C2`), `curated` = green (`#7DA544`)
- Admin = `is_superuser` OR `get_user_role_on_catalog_item(user, item).level >= 4`
- All new views are `LoginRequiredMixin` + 403 on non-admin access
- Edit page URL names: `catalog_model_edit`, `catalog_dataset_edit`
- `EntityVersion.metadata` is updated in-place (no new version row)
- `CatalogBrowseView` uses `user_has_role_on_object(user, catalog, min_level=4)` for its `is_admin` check — NOT `get_user_role_on_catalog_item`

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `pipes/catalog/models.py` | Modify | Add `Status` TextChoices + `status` field to `CatalogItem` |
| `pipes/catalog/migrations/0002_catalogitem_status.py` | Create | Migration for new field |
| `pipes/catalog/utils.py` | Modify | Add `curated_only=True` param to `get_visible_catalog_items()` |
| `pipes/catalog/views/CatalogItemEditView.py` | Create | Admin edit page — metadata + status POST handler |
| `pipes/catalog/views/__init__.py` | Modify | Export `CatalogItemEditView` |
| `pipes/catalog/urls.py` | Modify | Add `catalog_model_edit` + `catalog_dataset_edit` URL patterns |
| `pipes/catalog/templates/catalog-item-edit.html` | Create | Edit page template (two-column, metadata form + status card) |
| `pipes/catalog/templates/catalog-model-detail.html` | Modify | Add status badge + "Edit & Curate" in Actions dropdown |
| `pipes/catalog/templates/catalog-dataset-detail.html` | Modify | Add status badge + "Edit & Curate" in Actions dropdown |
| `pipes/catalog/templates/catalog-model-list.html` | Modify | Add Status column for admins in list view; pass `is_admin` from view |
| `pipes/catalog/templates/catalog-dataset-list.html` | Modify | Add Status column for admins in list view; pass `is_admin` from view |
| `pipes/catalog/templates/catalog-browse.html` | Modify | Add status badge next to item name for admins |
| `pipes/catalog/views/CatalogModelListView.py` | Modify | Pass `curated_only=not is_admin` + `is_admin` to context |
| `pipes/catalog/views/CatalogDatasetListView.py` | Modify | Pass `curated_only=not is_admin` + `is_admin` to context |
| `pipes/catalog/views/CatalogView.py` | Modify | Pass `curated_only=True` (landing page always shows curated only) |
| `pipes/catalog/views/CatalogBrowseView.py` | Modify | Filter items by status using `curated_only=not is_admin` |
| `pipes/catalog/views/CatalogModelDetailView.py` | Modify | Pass `curated_only=not is_admin` to `get_visible_catalog_items()` |
| `pipes/catalog/views/CatalogDatasetDetailView.py` | Modify | Pass `curated_only=not is_admin` to `get_visible_catalog_items()` |
| `pipes/catalog/tests/test_catalog_curation.py` | Create | Tests for model, utils, and edit view |
| `pipes/catalog/tests/test_catalog_model_list_view.py` | Modify | Update existing tests to create `curated` items; add admin-visibility test |
| `pipes/catalog/tests/test_catalog_dataset_list_view.py` | Modify | Same |
| `pipes/catalog/tests/test_catalog_model_detail_view.py` | Modify | Update `make_catalog_model_entry` to set `status='curated'`; add admin-sees-uncurated test |
| `pipes/catalog/tests/test_catalog_browse_view.py` | Modify | Update fixtures to create curated items |
| `pipes/catalog/tests/test_catalog_view.py` | Modify | Update fixtures to create curated items |
| `docs/ADRs/0012-catalog-design.md` | Modify | Add curation lifecycle section |
| `CLAUDE.md` | Modify | Update catalog app description |

---

## Task 1: Add `status` field to `CatalogItem` and generate migration

**Files:**
- Modify: `pipes/catalog/models.py`
- Create: `pipes/catalog/migrations/0002_catalogitem_status.py`

**Interfaces:**
- Produces: `CatalogItem.Status.UNCURATED`, `CatalogItem.Status.IN_CURATION`, `CatalogItem.Status.CURATED` — used by all subsequent tasks
- Produces: `CatalogItem.status` field defaulting to `'uncurated'`

- [ ] **Step 1: Add `Status` choices and `status` field to `CatalogItem`**

In `pipes/catalog/models.py`, replace the `CatalogItem` class definition with:

```python
class CatalogItem(models.Model):
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_items',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_items',
        verbose_name='Entity Version',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNCURATED,
        verbose_name='Status',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    note = models.TextField(blank=True, verbose_name='Note')

    class Meta:
        verbose_name = 'Catalog Item'
        verbose_name_plural = 'Catalog Items'
        db_table = 'pipes_catalog_items'
        ordering = ['-created_at']

    def __str__(self):
        return str(self.entity)
```

- [ ] **Step 2: Generate migration**

```bash
docker compose exec app python manage.py makemigrations catalog --name catalogitem_status --settings pipes.settings.local
```

Expected output: `Migrations for 'catalog': pipes/catalog/migrations/0002_catalogitem_status.py`

- [ ] **Step 3: Apply migration**

```bash
docker compose exec app python manage.py migrate catalog --settings pipes.settings.local
```

Expected output: `Applying catalog.0002_catalogitem_status... OK`

- [ ] **Step 4: Write a quick smoke test for the new field**

Create `pipes/catalog/tests/test_catalog_curation.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_item(name='test', status=CatalogItem.Status.UNCURATED, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, status=status, created_by=user)


class CatalogItemStatusFieldTest(TestCase):

    def test_default_status_is_uncurated(self):
        e = Entity.objects.create(family='default', kind='catalog_model', name='x')
        ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={})
        item = CatalogItem.objects.create(entity=e, entity_version=ev)
        self.assertEqual(item.status, CatalogItem.Status.UNCURATED)

    def test_can_set_in_curation(self):
        item = make_item(status=CatalogItem.Status.IN_CURATION)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.IN_CURATION)

    def test_can_set_curated(self):
        item = make_item(status=CatalogItem.Status.CURATED)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.CURATED)
```

- [ ] **Step 5: Run the test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation.CatalogItemStatusFieldTest --settings pipes.settings.local
```

Expected: `OK` (3 tests)

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/migrations/0002_catalogitem_status.py pipes/catalog/tests/test_catalog_curation.py
git commit -m "feat: add status field to CatalogItem (uncurated/in_curation/curated)"
```

---

## Task 2: Update `get_visible_catalog_items()` to support `curated_only` parameter

**Files:**
- Modify: `pipes/catalog/utils.py`
- Modify: `pipes/catalog/tests/test_catalog_curation.py`

**Interfaces:**
- Consumes: `CatalogItem.Status.CURATED` from Task 1
- Produces: `get_visible_catalog_items(user, kind, curated_only=True)` — all callers that pass `curated_only=False` see all statuses; default `True` preserves existing behavior for views not yet updated

- [ ] **Step 1: Write failing tests for `curated_only` behavior**

Add to `pipes/catalog/tests/test_catalog_curation.py`:

```python
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_visible_catalog_items


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


class GetVisibleCatalogItemsCuratedOnlyTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.admin_role = make_role('Admin', 4)
        self.curated = make_item('curated', status=CatalogItem.Status.CURATED)
        self.pending = make_item('pending', status=CatalogItem.Status.UNCURATED)
        self.in_curation = make_item('in_curation', status=CatalogItem.Status.IN_CURATION)
        make_public_catalog([self.curated, self.pending, self.in_curation])

    def test_curated_only_true_hides_noncurated(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=True)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
        self.assertNotIn(self.in_curation.pk, pks)

    def test_curated_only_false_shows_all(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertIn(self.pending.pk, pks)
        self.assertIn(self.in_curation.pk, pks)

    def test_default_is_curated_only(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_anonymous_user_sees_only_curated(self):
        from django.contrib.auth.models import AnonymousUser
        anon = AnonymousUser()
        qs = get_visible_catalog_items(anon, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation.GetVisibleCatalogItemsCuratedOnlyTest --settings pipes.settings.local
```

Expected: FAIL — `TypeError: get_visible_catalog_items() got an unexpected keyword argument 'curated_only'`

- [ ] **Step 3: Update `get_visible_catalog_items()` in `pipes/catalog/utils.py`**

Replace the function signature and body — add `curated_only=True` and apply the filter at the end of every return path:

```python
def get_visible_catalog_items(user, kind, curated_only=True):
    """Return CatalogItem queryset visible to user for the given entity kind.

    Visibility rules (OR):
      1. Item belongs to a Catalog with is_public=True
      2. User has a UserResourceBinding on any Catalog containing the item
      3. User has a GroupResourceBinding (via group membership) on any Catalog containing the item
      4. User has a direct UserResourceBinding on the underlying Entity (publisher auto-binding)
      5. User is a superuser (sees everything)

    If curated_only=True (default), further filters to status='curated' only.
    Pass curated_only=False to include uncurated and in_curation items (admin use).
    """
    from pipes.catalog.models import CatalogItem as _CatalogItem
    base_qs = CatalogItem.objects.filter(entity__kind=kind)
    if curated_only:
        base_qs = base_qs.filter(status=_CatalogItem.Status.CURATED)

    if not user.is_authenticated:
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_entity = ContentType.objects.get_for_model(Entity)

    direct_catalog_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct_catalog,
    ).values_list('object_id', flat=True)

    group_catalog_ids = GroupResourceBinding.objects.filter(
        content_type=ct_catalog,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    direct_entity_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct_entity,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__is_public=True) |
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()
```

Note: The `from pipes.catalog.models import CatalogItem as _CatalogItem` import is needed because `CatalogItem` is already imported at the module level — use the alias to access `.Status`.

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation.GetVisibleCatalogItemsCuratedOnlyTest --settings pipes.settings.local
```

Expected: `OK` (4 tests)

- [ ] **Step 5: Run all catalog tests to check for regressions**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Existing tests use `CatalogItem.objects.create(...)` without `status=` — they will now default to `uncurated` and become invisible to non-admin queryset calls. Some tests will fail. We fix those in Task 3.

- [ ] **Step 6: Commit the utils change only**

```bash
git add pipes/catalog/utils.py pipes/catalog/tests/test_catalog_curation.py
git commit -m "feat: add curated_only param to get_visible_catalog_items()"
```

---

## Task 3: Fix existing tests broken by status default

**Files:**
- Modify: `pipes/catalog/tests/test_catalog_model_list_view.py`
- Modify: `pipes/catalog/tests/test_catalog_dataset_list_view.py`
- Modify: `pipes/catalog/tests/test_catalog_model_detail_view.py`
- Modify: `pipes/catalog/tests/test_catalog_dataset_detail_view.py`
- Modify: `pipes/catalog/tests/test_catalog_browse_view.py`
- Modify: `pipes/catalog/tests/test_catalog_view.py`

**Interfaces:**
- Consumes: `CatalogItem.Status.CURATED` from Task 1
- The fix is uniform: every `CatalogItem.objects.create(...)` call in tests that expects the item to be visible to non-admin queries must pass `status=CatalogItem.Status.CURATED`

- [ ] **Step 1: Run all catalog tests to identify failures**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Note all failing test names. The root cause is always the same: `CatalogItem.objects.create(...)` defaults to `uncurated` so `get_visible_catalog_items(user, kind)` (with `curated_only=True`) no longer returns them.

- [ ] **Step 2: Fix `test_catalog_model_list_view.py`**

In `make_catalog_model()`, add `status=CatalogItem.Status.CURATED`:

```python
from pipes.catalog.models import Catalog, CatalogItem

def make_catalog_model(name, type_val='Capacity Expansion', user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'catalog_schema': 'default_catalog_model',
            'type': type_val,
            'description': f'Description of {name}',
            'requirements': {},
            'other': {},
        },
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user,
                                      status=CatalogItem.Status.CURATED)
    return e, ev, item
```

- [ ] **Step 3: Fix `test_catalog_dataset_list_view.py`**

Find the `make_catalog_dataset()` helper (or equivalent) and add `status=CatalogItem.Status.CURATED` to every `CatalogItem.objects.create(...)` call in that file.

- [ ] **Step 4: Fix `test_catalog_model_detail_view.py`**

In `make_catalog_model_entry()`, add `status=CatalogItem.Status.CURATED`:

```python
def make_catalog_model_entry(name, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user,
                                      status=CatalogItem.Status.CURATED)
    return e, ev, item
```

- [ ] **Step 5: Fix `test_catalog_dataset_detail_view.py`**

Same pattern: add `status=CatalogItem.Status.CURATED` to `CatalogItem.objects.create(...)` in the fixture helper.

- [ ] **Step 6: Fix `test_catalog_browse_view.py` and `test_catalog_view.py`**

Same pattern in both: add `status=CatalogItem.Status.CURATED` to every `CatalogItem.objects.create(...)` in fixture helpers.

- [ ] **Step 7: Run all catalog tests to confirm green**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/tests/
git commit -m "fix: update catalog test fixtures to use status=curated"
```

---

## Task 4: Update list views and `CatalogView` to pass `curated_only` and `is_admin`

**Files:**
- Modify: `pipes/catalog/views/CatalogModelListView.py`
- Modify: `pipes/catalog/views/CatalogDatasetListView.py`
- Modify: `pipes/catalog/views/CatalogView.py`
- Modify: `pipes/catalog/views/CatalogModelDetailView.py`
- Modify: `pipes/catalog/views/CatalogDatasetDetailView.py`
- Modify: `pipes/catalog/views/CatalogBrowseView.py`

**Interfaces:**
- Consumes: `get_visible_catalog_items(user, kind, curated_only=True)` from Task 2
- Produces: `is_admin` in context for `CatalogModelListView` and `CatalogDatasetListView` (used by templates in Task 6)

- [ ] **Step 1: Update `CatalogModelListView.py`**

Replace the entire file content:

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        is_admin = user.is_superuser if hasattr(user, 'is_superuser') else False

        items = list(
            get_visible_catalog_items(user, 'catalog_model', curated_only=not is_admin)
            .select_related('entity_version')
        )

        all_types = sorted(set(
            e.entity_version.metadata.get('type', '')
            for e in items
            if e.entity_version.metadata.get('type', '')
        ))

        total_count = len(items)

        if active_type:
            entries = [e for e in items if e.entity_version.metadata.get('type') == active_type]
        else:
            entries = items

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        context['entries'] = entries
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        context['is_admin'] = is_admin
        return context
```

Note: `is_admin` for the list view is a simplified check (superuser only) since there is no single item to call `get_user_role_on_catalog_item()` on. Admins who are superusers see all items; other admins (role-based) see only curated items in the list. This is acceptable — only superusers need to triage uncurated items in the global list.

- [ ] **Step 2: Update `CatalogDatasetListView.py`**

Replace the entire file content:

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetListView(TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        is_admin = user.is_superuser if hasattr(user, 'is_superuser') else False

        items = list(
            get_visible_catalog_items(user, 'catalog_dataset', curated_only=not is_admin)
            .select_related('entity_version')
        )

        all_formats = sorted(set(
            e.entity_version.metadata.get('data_format', '')
            for e in items
            if e.entity_version.metadata.get('data_format', '')
        ))

        total_count = len(items)

        if active_format:
            entries = [e for e in items if e.entity_version.metadata.get('data_format') == active_format]
        else:
            entries = items

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        context['entries'] = entries
        context['all_formats'] = all_formats
        context['active_format'] = active_format
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        context['is_admin'] = is_admin
        return context
```

- [ ] **Step 3: Update `CatalogView.py`**

`CatalogView` is the public landing page — always show only curated items regardless of user. Replace the entire file:

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = get_visible_catalog_items(user, 'catalog_model', curated_only=True)
        dataset_qs = get_visible_catalog_items(user, 'catalog_dataset', curated_only=True)

        context['recent_catalog_models'] = (
            model_qs.select_related('entity_version').order_by('-created_at')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity_version').order_by('-created_at')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context
```

- [ ] **Step 4: Update `CatalogModelDetailView.py`**

Admins need to be able to view uncurated items to curate them. Replace the entire file:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items


class CatalogModelDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        role = None
        # First attempt: curated_only=True (fast path for non-admins)
        qs = get_visible_catalog_items(request.user, 'catalog_model', curated_only=True)
        entry = qs.select_related('entity', 'entity_version', 'created_by').prefetch_related(
            'catalog_groups', 'catalogs'
        ).filter(pk=pk).first()

        if entry is None:
            # Item not found in curated set — check if user is admin and item exists uncurated
            qs_all = get_visible_catalog_items(request.user, 'catalog_model', curated_only=False)
            entry = get_object_or_404(
                qs_all.select_related('entity', 'entity_version', 'created_by')
                .prefetch_related('catalog_groups', 'catalogs'),
                pk=pk,
            )
            role = get_user_role_on_catalog_item(request.user, entry)
            if not request.user.is_superuser and (role is None or role.level < 4):
                from django.http import Http404
                raise Http404

        entity = entry.entity
        if role is None:
            role = get_user_role_on_catalog_item(request.user, entry)
        is_admin = request.user.is_superuser or (role is not None and role.level >= 4)

        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
            'is_admin': is_admin,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_model'
        ).order_by('-created_at')
        ctx['is_admin'] = request.user.is_superuser or (role is not None and role.level >= 4)
        return render(request, 'catalog-model-detail.html', ctx)
```

- [ ] **Step 5: Update `CatalogDatasetDetailView.py`**

Same pattern as model detail view. Replace the entire file:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items


class CatalogDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        role = None
        qs = get_visible_catalog_items(request.user, 'catalog_dataset', curated_only=True)
        entry = qs.select_related('entity', 'entity_version', 'created_by').prefetch_related(
            'catalog_groups', 'catalogs'
        ).filter(pk=pk).first()

        if entry is None:
            qs_all = get_visible_catalog_items(request.user, 'catalog_dataset', curated_only=False)
            entry = get_object_or_404(
                qs_all.select_related('entity', 'entity_version', 'created_by')
                .prefetch_related('catalog_groups', 'catalogs'),
                pk=pk,
            )
            role = get_user_role_on_catalog_item(request.user, entry)
            if not request.user.is_superuser and (role is None or role.level < 4):
                from django.http import Http404
                raise Http404

        entity = entry.entity
        if role is None:
            role = get_user_role_on_catalog_item(request.user, entry)
        is_admin = request.user.is_superuser or (role is not None and role.level >= 4)

        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
            'is_admin': is_admin,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_dataset'
        ).order_by('-created_at')
        ctx['is_admin'] = request.user.is_superuser or (role is not None and role.level >= 4)
        return render(request, 'catalog-dataset-detail.html', ctx)
```

- [ ] **Step 6: Update `CatalogBrowseView.py`**

`CatalogBrowseView` does not use `get_visible_catalog_items()` directly — it fetches items via `catalog.items` and `CatalogGroup.items`. Filter those querysets by status for non-admins. Replace the entire file:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.catalog.utils import get_visible_catalogs


class CatalogBrowseView(LoginRequiredMixin, View):

    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=4)

        status_filter = Q() if is_admin else Q(status=CatalogItem.Status.CURATED)

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.filter(status_filter).select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            items = list(group.items.all())
            for item in items:
                grouped_item_ids.add(item.pk)
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_items = list(
            catalog.items.filter(status_filter).select_related('entity_version', 'entity')
            .exclude(pk__in=grouped_item_ids)
        )

        view_mode = request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        return render(request, 'catalog-browse.html', {
            'catalog': catalog,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'has_items': bool(grouped_item_ids or ungrouped_items),
            'is_admin': is_admin,
            'view_mode': view_mode,
            'right_sidebar_hidden': True,
        })
```

- [ ] **Step 7: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass (existing tests fixture data now uses `status=CatalogItem.Status.CURATED` from Task 3).

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/views/CatalogModelListView.py pipes/catalog/views/CatalogDatasetListView.py pipes/catalog/views/CatalogView.py pipes/catalog/views/CatalogModelDetailView.py pipes/catalog/views/CatalogDatasetDetailView.py pipes/catalog/views/CatalogBrowseView.py
git commit -m "feat: pass curated_only to get_visible_catalog_items() in all catalog views"
```

---

## Task 5: Create `CatalogItemEditView`

**Files:**
- Create: `pipes/catalog/views/CatalogItemEditView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`

**Interfaces:**
- Consumes: `get_visible_catalog_items(user, kind, curated_only=False)` to resolve item (admin sees all statuses)
- Consumes: `get_user_role_on_catalog_item(user, item)` for the 403 check
- Consumes: `CatalogItem.Status` choices
- Produces: `GET /catalog/models/<pk>/edit/` → `catalog_model_edit`
- Produces: `GET /catalog/datasets/<pk>/edit/` → `catalog_dataset_edit`
- Produces: `POST` saves `entity_version.metadata` + `catalog_item.status` + `catalog_item.note` and redirects to detail page

- [ ] **Step 1: Write failing tests for `CatalogItemEditView`**

Add to `pipes/catalog/tests/test_catalog_curation.py`:

```python
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


class CatalogItemEditViewTest(TestCase):

    def setUp(self):
        self.admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer', password='pass')

        e = Entity.objects.create(family='default', kind='catalog_model', name='test_model',
                                  created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'test_model', 'type': 'Capacity Expansion',
                      'description': 'old desc', 'requirements': {}, 'other': {}},
        )
        self.item = CatalogItem.objects.create(
            entity=e, entity_version=self.ev,
            status=CatalogItem.Status.UNCURATED, created_by=self.admin_user,
        )
        cat = Catalog.objects.create(name='C', is_public=False, created_by=self.admin_user)
        cat.items.add(self.item)
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.admin_user, content_type=ct_catalog, object_id=cat.pk, role=self.admin_role,
        )
        UserResourceBinding.objects.create(
            user=self.viewer_user, content_type=ct_entity, object_id=e.pk, role=self.viewer_role,
        )
        self.model_edit_url = reverse('catalog_model_edit', kwargs={'pk': self.item.pk})

    def test_login_required(self):
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.viewer_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 403)

    def test_admin_can_get_edit_page(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('entry', response.context)

    def test_post_updates_status(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.model_edit_url, {
            'status': CatalogItem.Status.CURATED,
            'note': 'looks good',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'old desc',
        })
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, CatalogItem.Status.CURATED)
        self.assertEqual(self.item.note, 'looks good')

    def test_post_updates_metadata_in_place(self):
        self.client.force_login(self.admin_user)
        ev_pk_before = self.ev.pk
        self.client.post(self.model_edit_url, {
            'status': CatalogItem.Status.IN_CURATION,
            'note': '',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'new description',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.pk, ev_pk_before)  # same row, not a new version
        self.assertEqual(self.ev.metadata['description'], 'new description')

    def test_post_invalid_status_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.model_edit_url, {
            'status': 'bad_value',
            'note': '',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'desc',
        })
        self.assertEqual(response.status_code, 200)  # re-renders form with error
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation.CatalogItemEditViewTest --settings pipes.settings.local
```

Expected: FAIL — `NoReverseMatch: Reverse for 'catalog_model_edit' not found`

- [ ] **Step 3: Create `CatalogItemEditView.py`**

Create `pipes/catalog/views/CatalogItemEditView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.models import CatalogItem
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items

VALID_STATUSES = {s.value for s in CatalogItem.Status}


class CatalogItemEditView(LoginRequiredMixin, View):
    """Admin-only edit page for a CatalogItem — updates metadata in-place and status."""

    kind_map = {
        'catalog_model': {
            'detail_url_name': 'catalog_model_detail',
            'fields': ['name', 'display_name', 'catalog_schema', 'schema_version',
                       'type', 'description'],
        },
        'catalog_dataset': {
            'detail_url_name': 'catalog_dataset_detail',
            'fields': ['name', 'display_name', 'description', 'version',
                       'previous_version', 'data_format', 'resource_url'],
        },
    }

    def _resolve(self, request, pk, kind):
        qs = get_visible_catalog_items(request.user, kind, curated_only=False)
        entry = get_object_or_404(
            qs.select_related('entity', 'entity_version', 'created_by')
            .prefetch_related('catalog_groups', 'catalogs'),
            pk=pk,
        )
        if not request.user.is_superuser:
            role = get_user_role_on_catalog_item(request.user, entry)
            if role is None or role.level < 4:
                raise PermissionDenied
        return entry

    def get(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        return render(request, 'catalog-item-edit.html', {
            'entry': entry,
            'meta': entry.entity_version.metadata,
            'kind': kind,
            'status_choices': CatalogItem.Status.choices,
            'field_names': self.kind_map[kind]['fields'],
        })

    def post(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        new_status = request.POST.get('status', '').strip()
        if new_status not in VALID_STATUSES:
            return render(request, 'catalog-item-edit.html', {
                'entry': entry,
                'meta': entry.entity_version.metadata,
                'kind': kind,
                'status_choices': CatalogItem.Status.choices,
                'field_names': self.kind_map[kind]['fields'],
                'error': f'Invalid status: {new_status}',
            }, status=200)

        fields = self.kind_map[kind]['fields']
        new_metadata = dict(entry.entity_version.metadata)
        for field in fields:
            val = request.POST.get(field, '').strip()
            if val:
                new_metadata[field] = val
            elif field in new_metadata:
                new_metadata[field] = val  # allow clearing optional fields

        with transaction.atomic():
            ev = entry.entity_version
            ev.metadata = new_metadata
            ev.save(update_fields=['metadata'])
            entry.status = new_status
            entry.note = request.POST.get('note', '').strip()
            entry.save(update_fields=['status', 'note'])

        detail_url_name = self.kind_map[kind]['detail_url_name']
        return redirect(reverse(detail_url_name, kwargs={'pk': entry.pk}))
```

- [ ] **Step 4: Wire URLs in `CatalogItemEditView` — it needs `kind` passed from URL dispatch**

The view uses a `kind` kwarg injected at the URL level. Update `pipes/catalog/urls.py` — add after the existing model/dataset URL patterns:

```python
from .views import (
    # ... existing imports ...
    CatalogItemEditView,
)

# Add inside urlpatterns:
path('catalog/models/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_model'}, name='catalog_model_edit'),
path('catalog/datasets/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_dataset'}, name='catalog_dataset_edit'),
```

The full updated `urls.py`:

```python
from django.urls import path

from .views import (
    CatalogView,
    CatalogListView,
    CatalogCreateView,
    CatalogDetailView,
    CatalogUpdateView,
    CatalogAccessGroupAddView,
    CatalogAccessGroupRevokeView,
    CatalogGroupAccessGroupAddView,
    CatalogGroupAccessGroupRevokeView,
    CatalogDeleteView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
    CatalogDatasetDeleteView,
    CatalogBrowseView,
    CatalogItemEditView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalogs/', CatalogListView.as_view(), name='catalog_list'),
    path('catalogs/create/', CatalogCreateView.as_view(), name='catalog_create'),
    path('catalogs/<int:pk>/', CatalogDetailView.as_view(), name='catalog_detail'),
    path('catalogs/<int:pk>/browse/', CatalogBrowseView.as_view(), name='catalog_browse'),
    path('catalogs/<int:pk>/update/', CatalogUpdateView.as_view(), name='catalog_update'),
    path('catalogs/<int:pk>/delete/', CatalogDeleteView.as_view(), name='catalog_delete'),
    path('catalogs/<int:pk>/access/add/', CatalogAccessGroupAddView.as_view(), name='catalog_access_group_add'),
    path('catalogs/<int:pk>/access/<int:gid>/revoke/', CatalogAccessGroupRevokeView.as_view(), name='catalog_access_group_revoke'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/add/', CatalogGroupAccessGroupAddView.as_view(), name='catalog_group_access_group_add'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/revoke/', CatalogGroupAccessGroupRevokeView.as_view(), name='catalog_group_access_group_revoke'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_model'}, name='catalog_model_edit'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_dataset'}, name='catalog_dataset_edit'),
    path('catalog/datasets/<int:pk>/delete/', CatalogDatasetDeleteView.as_view(), name='catalog_dataset_delete'),
]
```

- [ ] **Step 5: Export `CatalogItemEditView` from `__init__.py`**

Add to `pipes/catalog/views/__init__.py`:

```python
from .CatalogItemEditView import CatalogItemEditView
```

- [ ] **Step 6: Run the edit view tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation.CatalogItemEditViewTest --settings pipes.settings.local
```

Expected: `OK` (6 tests)

- [ ] **Step 7: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/views/CatalogItemEditView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_curation.py
git commit -m "feat: add CatalogItemEditView for admin curation of catalog items"
```

---

## Task 6: Create the edit page template

**Files:**
- Create: `pipes/catalog/templates/catalog-item-edit.html`

**Interfaces:**
- Consumes context from `CatalogItemEditView.get()`: `entry`, `meta`, `kind`, `status_choices`, `field_names`, optional `error`
- Produces: a form with `name`, `display_name`, `type`/`data_format`, `description`, and status selector; single Save button

- [ ] **Step 1: Create `catalog-item-edit.html`**

Create `pipes/catalog/templates/catalog-item-edit.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Edit {{ meta.display_name|default:meta.name }} | Catalog | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      {% if kind == 'catalog_model' %}
        <li class="breadcrumb-item"><a href="{% url 'catalog_model_list' %}">{{ kind_labels.catalog_model|default:"Models" }}</a></li>
        <li class="breadcrumb-item"><a href="{% url 'catalog_model_detail' entry.pk %}">{{ meta.display_name|default:meta.name }}</a></li>
      {% else %}
        <li class="breadcrumb-item"><a href="{% url 'catalog_dataset_list' %}">{{ kind_labels.catalog_dataset|default:"Datasets" }}</a></li>
        <li class="breadcrumb-item"><a href="{% url 'catalog_dataset_detail' entry.pk %}">{{ meta.display_name|default:meta.name }}</a></li>
      {% endif %}
      <li class="breadcrumb-item active" aria-current="page">Edit &amp; Curate</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  {# Page header #}
  <div class="d-flex justify-content-between align-items-start mb-4">
    <div class="d-flex align-items-center gap-3">
      <div class="catalog-card-avatar flex-shrink-0 {% if kind == 'catalog_dataset' %}catalog-dataset-card{% endif %}">
        <i class="fa-solid {% if kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %}"></i>
      </div>
      <div>
        <div class="d-flex align-items-center gap-2 mb-1">
          <h4 class="mb-0 fw-semibold">
            <span class="text-muted fw-normal">[Edit]</span> {{ meta.display_name|default:meta.name }}
          </h4>
          {# Current status badge #}
          {% if entry.status == 'curated' %}
            <span class="badge" style="font-size:0.7rem;background-color:#7DA544;">Curated</span>
          {% elif entry.status == 'in_curation' %}
            <span class="badge" style="font-size:0.7rem;background-color:#0079C2;">In Curation</span>
          {% else %}
            <span class="badge bg-secondary" style="font-size:0.7rem;">Uncurated</span>
          {% endif %}
        </div>
      </div>
    </div>
    <a href="#" class="btn btn-sm btn-outline-secondary" style="font-size:0.82rem;"
       onclick="history.length > 1 ? history.back() : location.href='{% if kind == 'catalog_model' %}{% url 'catalog_model_detail' entry.pk %}{% else %}{% url 'catalog_dataset_detail' entry.pk %}{% endif %}'; return false;">
      <i class="fa-solid fa-arrow-left me-1 fa-sm"></i>Back
    </a>
  </div>

  {% if error %}
  <div class="alert alert-danger">{{ error }}</div>
  {% endif %}

  <form method="post">
    {% csrf_token %}
    <div class="row g-4">

      {# Left column — metadata fields #}
      <div class="col-lg-8">
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-pen me-2" style="color:#0079C2;"></i>Metadata</h6>
          </div>
          <div class="card-body">

            <div class="mb-3">
              <label class="form-label fw-semibold small">Name <span class="text-danger">*</span></label>
              <input type="text" name="name" class="form-control form-control-sm"
                     value="{{ meta.name|default:'' }}" required>
            </div>

            <div class="mb-3">
              <label class="form-label fw-semibold small">Display Name</label>
              <input type="text" name="display_name" class="form-control form-control-sm"
                     value="{{ meta.display_name|default:'' }}">
            </div>

            {% if kind == 'catalog_model' %}
            <div class="mb-3">
              <label class="form-label fw-semibold small">Type <span class="text-danger">*</span></label>
              <input type="text" name="type" class="form-control form-control-sm"
                     value="{{ meta.type|default:'' }}" required>
            </div>
            <div class="mb-3">
              <label class="form-label fw-semibold small">Schema</label>
              <input type="text" name="catalog_schema" class="form-control form-control-sm"
                     value="{{ meta.catalog_schema|default:'' }}">
            </div>
            <div class="mb-3">
              <label class="form-label fw-semibold small">Schema Version</label>
              <input type="text" name="schema_version" class="form-control form-control-sm"
                     value="{{ meta.schema_version|default:'' }}">
            </div>
            {% else %}
            <div class="mb-3">
              <label class="form-label fw-semibold small">Version</label>
              <input type="text" name="version" class="form-control form-control-sm"
                     value="{{ meta.version|default:'' }}">
            </div>
            <div class="mb-3">
              <label class="form-label fw-semibold small">Previous Version</label>
              <input type="text" name="previous_version" class="form-control form-control-sm"
                     value="{{ meta.previous_version|default:'' }}">
            </div>
            <div class="mb-3">
              <label class="form-label fw-semibold small">Data Format</label>
              <input type="text" name="data_format" class="form-control form-control-sm"
                     value="{{ meta.data_format|default:'' }}">
            </div>
            <div class="mb-3">
              <label class="form-label fw-semibold small">Resource URL</label>
              <input type="url" name="resource_url" class="form-control form-control-sm"
                     value="{{ meta.resource_url|default:'' }}">
            </div>
            {% endif %}

            <div class="mb-3">
              <label class="form-label fw-semibold small">Description</label>
              <textarea name="description" class="form-control form-control-sm" rows="4">{{ meta.description|default:'' }}</textarea>
            </div>

          </div>
        </div>
      </div>

      {# Right column — status + note + record info #}
      <div class="col-lg-4">

        {# Status card #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-check me-2" style="color:#0079C2;"></i>Curation Status</h6>
          </div>
          <div class="card-body">
            {% for value, label in status_choices %}
            <div class="form-check mb-2">
              <input class="form-check-input" type="radio" name="status"
                     id="status_{{ value }}" value="{{ value }}"
                     {% if entry.status == value %}checked{% endif %}>
              <label class="form-check-label small" for="status_{{ value }}">
                {% if value == 'curated' %}
                  <span class="badge me-1" style="font-size:0.65rem;background-color:#7DA544;">Curated</span>
                {% elif value == 'in_curation' %}
                  <span class="badge me-1" style="font-size:0.65rem;background-color:#0079C2;">In Curation</span>
                {% else %}
                  <span class="badge me-1 bg-secondary" style="font-size:0.65rem;">Uncurated</span>
                {% endif %}
                {{ label }}
              </label>
            </div>
            {% endfor %}
          </div>
        </div>

        {# Note card #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-note-sticky me-2" style="color:#0079C2;"></i>Curator Note</h6>
          </div>
          <div class="card-body">
            <textarea name="note" class="form-control form-control-sm" rows="3"
                      placeholder="Optional notes about curation decisions...">{{ entry.note }}</textarea>
          </div>
        </div>

        {# Record Info card #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Record Info</h6>
          </div>
          <div class="card-body small">
            <p class="text-muted mb-1">Submitted by</p>
            <p class="mb-2">{% if entry.created_by %}{{ entry.created_by.get_full_name|default:entry.created_by.email }}{% else %}—{% endif %}</p>
            <p class="text-muted mb-1">Submitted</p>
            <p class="mb-2">{{ entry.created_at|date:"Y-m-d" }}</p>
            {% if entry.entity.configs.exists %}
            <p class="text-muted mb-1">Source Config</p>
            {% for cfg in entry.entity.configs.filter(context_kind=kind).order_by('-created_at')[:1] %}
            <p class="mb-0"><a href="{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}">{{ cfg.name }}</a></p>
            {% endfor %}
            {% endif %}
          </div>
        </div>

        {# Save button #}
        <button type="submit" class="btn btn-sm w-100"
                style="background-color:#0079C2;color:#fff;">
          <i class="fa-solid fa-floppy-disk me-1"></i>Save
        </button>

      </div>
    </div>
  </form>
</div>
{% endblock content %}
```

- [ ] **Step 2: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass (no template errors in tests; visual check done in Task 8).

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/templates/catalog-item-edit.html
git commit -m "feat: add catalog-item-edit.html template for curation edit page"
```

---

## Task 7: Add status badges and "Edit & Curate" to detail, list, and browse templates

**Files:**
- Modify: `pipes/catalog/templates/catalog-model-detail.html`
- Modify: `pipes/catalog/templates/catalog-dataset-detail.html`
- Modify: `pipes/catalog/templates/catalog-model-list.html`
- Modify: `pipes/catalog/templates/catalog-dataset-list.html`
- Modify: `pipes/catalog/templates/catalog-browse.html`

**Interfaces:**
- Consumes: `entry.status` on detail pages; `is_admin` on list pages (from Task 4); `item.status` in browse template
- All badges use colors: uncurated=`#626D72`, in_curation=`#0079C2`, curated=`#7DA544`

- [ ] **Step 1: Update `catalog-model-detail.html` — add status badge and "Edit & Curate" action**

In the page header section, add the status badge after the `<h4>` title. Find:

```html
          <div class="d-flex align-items-center gap-2 mb-1">
            <h4 class="mb-0 fw-semibold"><span class="text-muted fw-normal">[{{ kind_labels_singular.catalog_model|default:"Model" }}]</span> {{ meta.display_name|default:meta.name }}</h4>
          </div>
```

Replace with:

```html
          <div class="d-flex align-items-center gap-2 mb-1">
            <h4 class="mb-0 fw-semibold"><span class="text-muted fw-normal">[{{ kind_labels_singular.catalog_model|default:"Model" }}]</span> {{ meta.display_name|default:meta.name }}</h4>
            {% if entry.status == 'curated' %}
              <span class="badge" style="font-size:0.7rem;background-color:#7DA544;">Curated</span>
            {% elif entry.status == 'in_curation' %}
              <span class="badge" style="font-size:0.7rem;background-color:#0079C2;">In Curation</span>
            {% else %}
              <span class="badge bg-secondary" style="font-size:0.7rem;">Uncurated</span>
            {% endif %}
          </div>
```

Then in the Admin Actions dropdown, add "Edit & Curate" **before** the Danger Zone section. Find:

```html
          <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
```

Replace with:

```html
          <li>
            <a class="dropdown-item py-1" href="{% url 'catalog_model_edit' entry.pk %}">
              <i class="fa-solid fa-pen-to-square me-2 fa-sm"></i>Edit &amp; Curate
            </a>
          </li>
          <li><hr class="dropdown-divider"></li>
          <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
```

- [ ] **Step 2: Update `catalog-dataset-detail.html` — same changes**

Apply the same two changes as Step 1 but for dataset detail:
- Add status badge after the `<h4>` title (same badge HTML)
- Add "Edit & Curate" item in Actions dropdown using `{% url 'catalog_dataset_edit' entry.pk %}`

- [ ] **Step 3: Update `catalog-model-list.html` — add Status column for admins in list view**

In the list view `<thead>` (currently `Name | Type | Description | Created`), add a Status column only for admins. Find:

```html
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Description</th>
              <th>Created</th>
            </tr>
```

Replace with:

```html
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Description</th>
              <th>Created</th>
              {% if is_admin %}<th>Status</th>{% endif %}
            </tr>
```

In the list view `<tbody>` row, add the status cell. Find the closing `</tr>` of the row (after `<td class="text-muted">{{ entry.created_at|date:"Y-m-d" }}</td>`):

```html
              <td class="text-muted">{{ entry.created_at|date:"Y-m-d" }}</td>
            </tr>
```

Replace with:

```html
              <td class="text-muted">{{ entry.created_at|date:"Y-m-d" }}</td>
              {% if is_admin %}
              <td>
                {% if entry.status == 'curated' %}
                  <span class="badge" style="font-size:0.65rem;background-color:#7DA544;">Curated</span>
                {% elif entry.status == 'in_curation' %}
                  <span class="badge" style="font-size:0.65rem;background-color:#0079C2;">In Curation</span>
                {% else %}
                  <span class="badge bg-secondary" style="font-size:0.65rem;">Uncurated</span>
                {% endif %}
              </td>
              {% endif %}
            </tr>
```

- [ ] **Step 4: Update `catalog-dataset-list.html` — add Status column for admins**

Apply the same table header and body row changes as Step 3 to `catalog-dataset-list.html`. The dataset list has columns `Name | Format | Description | Version | Created`. Add `{% if is_admin %}<th>Status</th>{% endif %}` to the `<thead>` row, and add the corresponding `{% if is_admin %}<td>..badge..</td>{% endif %}` to the `<tbody>` row after `Created`.

- [ ] **Step 5: Update `catalog-browse.html` — add status badge for admins next to item name**

In both the list-view table rows and the grid cards inside `{% for item in gd.items %}` and `{% for item in ungrouped_items %}` loops, add the status badge after the item name link (for admins only).

In list view rows, find:

```html
            <td>
              <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}">
                {{ meta.display_name|default:meta.name }}
              </a>
            </td>
```

Replace with:

```html
            <td>
              <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}">
                {{ meta.display_name|default:meta.name }}
              </a>
              {% if is_admin %}
                {% if item.status == 'curated' %}
                  <span class="badge ms-1" style="font-size:0.6rem;background-color:#7DA544;">Curated</span>
                {% elif item.status == 'in_curation' %}
                  <span class="badge ms-1" style="font-size:0.6rem;background-color:#0079C2;">In Curation</span>
                {% else %}
                  <span class="badge ms-1 bg-secondary" style="font-size:0.6rem;">Uncurated</span>
                {% endif %}
              {% endif %}
            </td>
```

Apply the same pattern inside grid card divs, after the `.catalog-card-name` div. There are two loops in `catalog-browse.html` with identical structure (`gd.items` and `ungrouped_items`) — update both.

- [ ] **Step 6: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/templates/
git commit -m "feat: add status badges and Edit & Curate link to catalog templates"
```

---

## Task 8: Update ADR, CLAUDE.md, and do a final test run

**Files:**
- Modify: `docs/ADRs/0012-catalog-design.md`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Add curation lifecycle section to ADR 0012**

Open `docs/ADRs/0012-catalog-design.md` and update the `**Updated:**` date line to include today's date. Then append a new section `### 19. Curation Lifecycle` before the `## Consequences` section:

```markdown
### 19. Curation Lifecycle

`CatalogItem` carries a `status` field (`CharField`, max 20) with three states:

| Value | Label | Meaning |
|-------|-------|---------|
| `uncurated` | Uncurated | Default on ingestion — not yet reviewed |
| `in_curation` | In Curation | Admin has begun reviewing |
| `curated` | Curated | Approved and visible to all eligible users |

**Default:** `uncurated` — set automatically on ingestion via `_ingest_catalog_items()`.

**Visibility:** `get_visible_catalog_items(user, kind, curated_only=True)` filters to
`status='curated'` by default. Pass `curated_only=False` to see all statuses (admin use only).
`CatalogView` (landing page) always uses `curated_only=True`.

**Curation edit page:** `CatalogItemEditView` at `GET/POST /catalog/models/<pk>/edit/`
(`catalog_model_edit`) and `/catalog/datasets/<pk>/edit/` (`catalog_dataset_edit`). Admin-only
(403 otherwise). POST saves `EntityVersion.metadata` in place (no new version row) and updates
`CatalogItem.status` + `CatalogItem.note` atomically. Entry point: "Edit & Curate" in the
Actions dropdown on the detail pages (Admin only).

**Rejection is implicit:** items that are not advanced to `curated` remain `uncurated` or
`in_curation` and are not visible to non-admin users. No explicit rejected state.

**Badge colors:** `uncurated` grey (`#626D72`), `in_curation` blue (`#0079C2`), `curated`
green (`#7DA544`).
```

- [ ] **Step 2: Update `CLAUDE.md` catalog app description**

In `CLAUDE.md`, find the `catalog` bullet in the "Key domain apps" section and update the `CatalogItem` description to include the status field and curation lifecycle. Add after the existing `CatalogItem` model description:

```
`CatalogItem.status` — three-state curation lifecycle (`uncurated` default on ingestion, `in_curation`, `curated`); `get_visible_catalog_items(user, kind, curated_only=True)` filters to curated-only by default; `CatalogItemEditView` at `/catalog/models/<pk>/edit/` and `/catalog/datasets/<pk>/edit/` (`catalog_model_edit`, `catalog_dataset_edit`) — Admin-only, edits `EntityVersion.metadata` in-place + changes status; status badges: uncurated=grey, in_curation=blue, curated=green; `catalog-item-edit.html` template
```

- [ ] **Step 3: Run the full catalog test suite one final time**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all pass, no errors.

- [ ] **Step 4: Commit docs**

```bash
git add docs/ADRs/0012-catalog-design.md CLAUDE.md
git commit -m "docs: document catalog curation lifecycle in ADR 0012 and CLAUDE.md"
```

---

## Self-Review Notes

- All `CatalogItem.Status` values (`UNCURATED`, `IN_CURATION`, `CURATED`) are defined in Task 1 and used consistently by name across all tasks.
- `get_visible_catalog_items(user, kind, curated_only=True)` signature is consistent across Tasks 2 and 4.
- The `kind` kwarg is passed via URL `kwargs` to `CatalogItemEditView` — standard Django pattern, no ambiguity.
- `CatalogBrowseView` uses `user_has_role_on_object(request.user, catalog, min_level=4)` (not `get_user_role_on_catalog_item`) — consistent with the existing view's approach since it checks against the Catalog, not an item.
- The detail view "two-pass" pattern (try curated first, then try all-statuses with admin check) means admins can navigate directly to uncurated item detail pages without needing to go through the edit page first.
- Template changes in Task 7 apply the same badge HTML pattern in four different template files — DRY would be a templatetag, but that's out of scope for this change.
