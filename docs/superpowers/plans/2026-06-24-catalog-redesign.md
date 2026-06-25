# Catalog Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the flat `CatalogEntry` model with a three-model hierarchy (`CatalogItem`, `Catalog`, `CatalogGroup`) that puts access control at the `Catalog` level rather than per-item.

**Architecture:** `CatalogEntry` is renamed to `CatalogItem` (losing `is_public` and `catalog_version`). A new `Catalog` model carries `is_public`, an M2M to `CatalogItem`, and is the RBAC target for `GroupResourceBinding`/`UserResourceBinding`. A new `CatalogGroup` model provides ordered display groupings within a `Catalog`. Visibility in `get_visible_catalog_items` is determined by Catalog membership rather than per-item flags. The config ingest helper is updated to accept an optional `Catalog` pk.

**Tech Stack:** Django, PostgreSQL, Python. Run tests with `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local`.

## Global Constraints

- Never use `.venv` or `pyenv` — always run tests via `docker compose exec app python manage.py test`.
- `CatalogItem` has no `is_public` or `catalog_version` fields.
- `is_public` lives on `Catalog` only.
- `GroupResourceBinding` and `UserResourceBinding` target `Catalog` objects (via ContentType on `Catalog` model), not `Entity` objects for catalog access.
- `CatalogGroup` is display-only — no RBAC role, scoped to one `Catalog`.
- A `CatalogItem` in a `CatalogGroup` must also be in the parent `Catalog.items` (enforced at application layer, not DB).
- `pipes/urls.py` is not modified.
- `db_table` for `CatalogItem` is `pipes_catalog_items` (new table name — this is a rename, handled by migration).

---

## File Map

**Modified:**
- `pipes/catalog/models.py` — replace `CatalogEntry` with `CatalogItem`, `Catalog`, `CatalogGroup`
- `pipes/catalog/utils.py` — rename function, rewrite visibility logic
- `pipes/catalog/views/CatalogView.py` — rename imports, update ordering field
- `pipes/catalog/views/CatalogModelListView.py` — rename import
- `pipes/catalog/views/CatalogModelDetailView.py` — rename import + `select_related`
- `pipes/catalog/views/CatalogModelDeleteView.py` — rename import + update delete logic
- `pipes/catalog/views/CatalogDatasetListView.py` — rename import
- `pipes/catalog/views/CatalogDatasetDetailView.py` — rename import + `select_related`
- `pipes/catalog/views/CatalogDatasetDeleteView.py` — rename import + update delete logic
- `pipes/catalog/views/__init__.py` — no change needed (re-exports by class name, unchanged)
- `pipes/catalog/admin.py` — register new models
- `pipes/catalog/templates/catalog-model-detail.html` — remove `entry.is_public`, `entry.published_by`, `entry.catalog_version`; use `entry.created_by`, `entry.created_at`
- `pipes/catalog/templates/catalog-dataset-detail.html` — same as model detail template
- `pipes/catalog/templates/catalog.html` — remove `entry.is_public` badge; update ordering
- `pipes/catalog/templates/catalog-model-list.html` — remove `entry.is_public` badge
- `pipes/catalog/templates/catalog-dataset-list.html` — remove `entry.is_public` badge
- `pipes/config/views/ConfigRecordUpdateView.py` — rename `_ingest_catalog_entries` → `_ingest_catalog_items`, update `CatalogEntry` → `CatalogItem`, remove `catalog_version`/`is_public` args, add optional `catalog` param
- `pipes/config/apis/ConfigSubmitAPI.py` — rename import
- `pipes/catalog/tests/test_catalog_view.py` — rewrite for new visibility model
- `pipes/catalog/tests/test_catalog_model_list_view.py` — rewrite for new visibility model
- `pipes/catalog/tests/test_catalog_dataset_list_view.py` — rewrite for new visibility model
- `pipes/catalog/tests/test_catalog_model_detail_view.py` — rewrite for new visibility model
- `pipes/catalog/tests/test_catalog_dataset_detail_view.py` — rewrite for new visibility model

**Created:**
- `pipes/catalog/migrations/0003_catalog_redesign.py` — rename table + remove fields + add Catalog + add CatalogGroup

---

### Task 1: Replace models and write migration

**Files:**
- Modify: `pipes/catalog/models.py`
- Create: `pipes/catalog/migrations/0003_catalog_redesign.py`
- Modify: `pipes/catalog/admin.py`

**Interfaces:**
- Produces:
  - `pipes.catalog.models.CatalogItem` — fields: `id`, `entity` FK, `entity_version` FK, `created_at`, `created_by`, `note`; `db_table='pipes_catalog_items'`
  - `pipes.catalog.models.Catalog` — fields: `id`, `name`, `description`, `is_public`, `items` M2M→`CatalogItem`, `created_by`, `created_at`; `db_table='pipes_catalogs'`
  - `pipes.catalog.models.CatalogGroup` — fields: `id`, `catalog` FK→`Catalog`, `name`, `description`, `order`, `items` M2M→`CatalogItem`; `db_table='pipes_catalog_groups'`

- [ ] **Step 1: Replace `pipes/catalog/models.py`**

```python
from django.contrib.auth.models import User
from django.db import models


class CatalogItem(models.Model):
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


class Catalog(models.Model):
    name = models.CharField(max_length=256, verbose_name='Name')
    description = models.TextField(blank=True, verbose_name='Description')
    is_public = models.BooleanField(default=False, verbose_name='Is Public')
    items = models.ManyToManyField(
        CatalogItem,
        blank=True,
        related_name='catalogs',
        verbose_name='Items',
    )
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')

    class Meta:
        verbose_name = 'Catalog'
        verbose_name_plural = 'Catalogs'
        db_table = 'pipes_catalogs'
        ordering = ['name']

    def __str__(self):
        return self.name


class CatalogGroup(models.Model):
    catalog = models.ForeignKey(
        Catalog,
        on_delete=models.CASCADE,
        related_name='groups',
        verbose_name='Catalog',
    )
    name = models.CharField(max_length=256, verbose_name='Name')
    description = models.TextField(blank=True, verbose_name='Description')
    order = models.PositiveIntegerField(default=0, verbose_name='Order')
    items = models.ManyToManyField(
        CatalogItem,
        blank=True,
        related_name='catalog_groups',
        verbose_name='Items',
    )

    class Meta:
        verbose_name = 'Catalog Group'
        verbose_name_plural = 'Catalog Groups'
        db_table = 'pipes_catalog_groups'
        ordering = ['catalog', 'order', 'name']

    def __str__(self):
        return f"{self.catalog.name} / {self.name}"
```

- [ ] **Step 2: Write the migration**

Create `pipes/catalog/migrations/0003_catalog_redesign.py`:

```python
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0002_catalogentry_is_public'),
        ('domain', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # Step 1: rename old table to new name
        migrations.RenameModel(
            old_name='CatalogEntry',
            new_name='CatalogItem',
        ),
        migrations.AlterModelOptions(
            name='catalogitem',
            options={
                'verbose_name': 'Catalog Item',
                'verbose_name_plural': 'Catalog Items',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AlterModelTable(
            name='catalogitem',
            table='pipes_catalog_items',
        ),
        # Step 2: remove old fields
        migrations.RemoveConstraint(
            model_name='catalogitem',
            name='catalog_catalogentry_entity_id_catalog_version_e7d1268a_uniq',
        ),
        migrations.RemoveField(
            model_name='catalogitem',
            name='catalog_version',
        ),
        migrations.RemoveField(
            model_name='catalogitem',
            name='is_public',
        ),
        # Step 3: rename published_* fields to created_*
        migrations.RenameField(
            model_name='catalogitem',
            old_name='published_at',
            new_name='created_at',
        ),
        migrations.RenameField(
            model_name='catalogitem',
            old_name='published_by',
            new_name='created_by',
        ),
        # Step 4: rename related_name on entity FK
        migrations.AlterField(
            model_name='catalogitem',
            name='entity',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='catalog_items',
                to='domain.entity',
                verbose_name='Entity',
            ),
        ),
        migrations.AlterField(
            model_name='catalogitem',
            name='entity_version',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='catalog_items',
                to='domain.entityversion',
                verbose_name='Entity Version',
            ),
        ),
        # Step 5: create Catalog model
        migrations.CreateModel(
            name='Catalog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=256, verbose_name='Name')),
                ('description', models.TextField(blank=True, verbose_name='Description')),
                ('is_public', models.BooleanField(default=False, verbose_name='Is Public')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Created At')),
                ('created_by', models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='Created By',
                )),
                ('items', models.ManyToManyField(
                    blank=True, related_name='catalogs',
                    to='catalog.catalogitem', verbose_name='Items',
                )),
            ],
            options={
                'verbose_name': 'Catalog',
                'verbose_name_plural': 'Catalogs',
                'db_table': 'pipes_catalogs',
                'ordering': ['name'],
            },
        ),
        # Step 6: create CatalogGroup model
        migrations.CreateModel(
            name='CatalogGroup',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=256, verbose_name='Name')),
                ('description', models.TextField(blank=True, verbose_name='Description')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='Order')),
                ('catalog', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='groups', to='catalog.catalog', verbose_name='Catalog',
                )),
                ('items', models.ManyToManyField(
                    blank=True, related_name='catalog_groups',
                    to='catalog.catalogitem', verbose_name='Items',
                )),
            ],
            options={
                'verbose_name': 'Catalog Group',
                'verbose_name_plural': 'Catalog Groups',
                'db_table': 'pipes_catalog_groups',
                'ordering': ['catalog', 'order', 'name'],
            },
        ),
    ]
```

- [ ] **Step 3: Update `pipes/catalog/admin.py`**

```python
from django.contrib import admin
from .models import CatalogItem, Catalog, CatalogGroup


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ['id', 'entity', 'entity_version', 'created_by', 'created_at']
    list_filter = ['entity__kind', 'entity__family']
    raw_id_fields = ['entity', 'entity_version', 'created_by']


@admin.register(Catalog)
class CatalogAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'is_public', 'created_by', 'created_at']
    list_filter = ['is_public']
    filter_horizontal = ['items']


@admin.register(CatalogGroup)
class CatalogGroupAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog', 'name', 'order']
    list_filter = ['catalog']
    filter_horizontal = ['items']
```

- [ ] **Step 4: Run the migration**

```bash
docker compose exec app python manage.py migrate catalog --settings pipes.settings.local
```

Expected: `Running migrations: Applying catalog.0003_catalog_redesign... OK`

- [ ] **Step 5: Run Django system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/migrations/0003_catalog_redesign.py pipes/catalog/admin.py
git commit -m "feat: replace CatalogEntry with CatalogItem + Catalog + CatalogGroup models"
```

---

### Task 2: Rewrite `get_visible_catalog_items` in utils.py

**Files:**
- Modify: `pipes/catalog/utils.py`

**Interfaces:**
- Consumes: `pipes.catalog.models.CatalogItem`, `pipes.catalog.models.Catalog` (Task 1)
- Produces: `get_visible_catalog_items(user, kind) -> QuerySet[CatalogItem]` — consumed by all views and tests

- [ ] **Step 1: Write the new `utils.py`**

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import Catalog, CatalogItem


def get_visible_catalog_items(user, kind):
    """Return CatalogItem queryset visible to user for the given entity kind."""
    base_qs = CatalogItem.objects.filter(entity__kind=kind)

    if not user.is_authenticated:
        # anonymous: only items in public catalogs
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_entity = ContentType.objects.get_for_model(CatalogItem.entity.field.related_model)

    # Catalogs the user can access directly
    direct_catalog_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_catalog,
    ).values_list('object_id', flat=True)

    # Catalogs the user can access via group membership
    group_catalog_ids = GroupResourceBinding.objects.filter(
        content_type=ct_catalog,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    # Direct UserResourceBinding on the CatalogItem entity itself (publisher auto-binding)
    from django.contrib.contenttypes.models import ContentType as CT
    from pipes.domain.models import Entity
    ct_entity = CT.objects.get_for_model(Entity)
    direct_entity_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_entity,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__is_public=True) |
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()
```

- [ ] **Step 2: Run the existing catalog tests to confirm import chain works**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local 2>&1 | tail -5
```

Expected: tests may fail due to old `CatalogEntry` references in test files (that's fine — tests get rewritten in Task 5). What must NOT happen: `ImportError` or `AttributeError` from `utils.py` itself.

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/utils.py
git commit -m "feat: rewrite get_visible_catalog_items using Catalog-level visibility"
```

---

### Task 3: Update all catalog views

**Files:**
- Modify: `pipes/catalog/views/CatalogView.py`
- Modify: `pipes/catalog/views/CatalogModelListView.py`
- Modify: `pipes/catalog/views/CatalogModelDetailView.py`
- Modify: `pipes/catalog/views/CatalogModelDeleteView.py`
- Modify: `pipes/catalog/views/CatalogDatasetListView.py`
- Modify: `pipes/catalog/views/CatalogDatasetDetailView.py`
- Modify: `pipes/catalog/views/CatalogDatasetDeleteView.py`

**Interfaces:**
- Consumes: `get_visible_catalog_items(user, kind)` (Task 2)

- [ ] **Step 1: Update `CatalogView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = get_visible_catalog_items(user, 'catalog_model')
        dataset_qs = get_visible_catalog_items(user, 'catalog_dataset')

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

- [ ] **Step 2: Update `CatalogModelListView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None

        items = list(
            get_visible_catalog_items(user, 'catalog_model').select_related('entity_version')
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
        return context
```

- [ ] **Step 3: Update `CatalogModelDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_visible_catalog_items


class CatalogModelDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_model').select_related(
                'entity', 'entity_version', 'created_by'
            ),
            pk=pk,
        )
        entity = entry.entity
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_model'
        ).order_by('-created_at')
        return render(request, 'catalog-model-detail.html', ctx)
```

- [ ] **Step 4: Update `CatalogModelDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_items


class CatalogModelDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_model').select_related('entity'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        with transaction.atomic():
            entry.delete()
            entity.delete()
        return redirect(reverse('catalog_model_list'))
```

- [ ] **Step 5: Update `CatalogDatasetListView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetListView(TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None

        items = list(
            get_visible_catalog_items(user, 'catalog_dataset').select_related('entity_version')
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
        return context
```

- [ ] **Step 6: Update `CatalogDatasetDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_dataset').select_related(
                'entity', 'entity_version', 'created_by'
            ),
            pk=pk,
        )
        entity = entry.entity
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_dataset'
        ).order_by('-created_at')
        return render(request, 'catalog-dataset-detail.html', ctx)
```

- [ ] **Step 7: Update `CatalogDatasetDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_dataset').select_related('entity'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        with transaction.atomic():
            entry.delete()
            entity.delete()
        return redirect(reverse('catalog_dataset_list'))
```

- [ ] **Step 8: Run Django check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 9: Commit**

```bash
git add pipes/catalog/views/
git commit -m "feat: update catalog views to use CatalogItem and get_visible_catalog_items"
```

---

### Task 4: Update config ingest helper and templates

**Files:**
- Modify: `pipes/config/views/ConfigRecordUpdateView.py`
- Modify: `pipes/config/apis/ConfigSubmitAPI.py`
- Modify: `pipes/catalog/templates/catalog-model-detail.html`
- Modify: `pipes/catalog/templates/catalog-dataset-detail.html`
- Modify: `pipes/catalog/templates/catalog.html`
- Modify: `pipes/catalog/templates/catalog-model-list.html`
- Modify: `pipes/catalog/templates/catalog-dataset-list.html`

**Interfaces:**
- Consumes: `pipes.catalog.models.CatalogItem` (Task 1)

- [ ] **Step 1: Update `_ingest_catalog_entries` in `ConfigRecordUpdateView.py`**

Find the function `_ingest_catalog_entries` (line ~23) and replace it with:

```python
def _ingest_catalog_items(validator, record, kind, family, user, catalog=None):
    """Create Entity + EntityVersion + CatalogItem for each validated catalog item.

    Returns list of created Entity PKs.
    """
    from pipes.access.models import AccessRole, UserResourceBinding
    from pipes.catalog.models import CatalogItem, Catalog
    from django.contrib.contenttypes.models import ContentType

    vd = validator.validated_data
    items = vd['catalog_models'] if kind == 'catalog_model' else vd['catalog_datasets']
    admin_role = AccessRole.objects.filter(name='Admin').first()
    ct_entity = ContentType.objects.get_for_model(Entity)
    entity_pks = []

    # Validate catalog access if provided
    if catalog is not None:
        from pipes.access.utils import user_has_role_on_object
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        if not user.is_superuser and not user_has_role_on_object(user, catalog, min_level=3):
            catalog = None  # silently drop — insufficient access

    for instance in items:
        entity = Entity.objects.create(
            family=family, kind=kind, name=instance.name, created_by=user,
        )
        ev = EntityVersion.objects.create(
            entity=entity, version=1, schema_version='v1',
            metadata=instance.model_dump(mode='json'),
            is_current=True, created_by=user,
        )
        item = CatalogItem.objects.create(
            entity=entity, entity_version=ev,
            created_by=user,
        )
        if admin_role:
            UserResourceBinding.objects.get_or_create(
                user=user, content_type=ct_entity, object_id=entity.pk,
                defaults={'role': admin_role},
            )
        if catalog is not None:
            catalog.items.add(item)
        record.entities.add(entity)
        entity_pks.append(entity.pk)
    return entity_pks
```

Also update the import at the top of the file — change:
```python
from pipes.catalog.models import CatalogEntry
```
to:
```python
from pipes.catalog.models import CatalogItem
```

Also find the call site at line ~786:
```python
entity_pks = _ingest_catalog_entries(validator, record, context_kind, family, request.user)
```
and replace with:
```python
entity_pks = _ingest_catalog_items(validator, record, context_kind, family, request.user)
```

Also find the second `CatalogEntry.objects.create` (around line 424, inside the project submit path for `record.is_catalog`) and replace with:
```python
if record.is_catalog:
    CatalogItem.objects.create(
        entity=project_entity,
        entity_version=EntityVersion.objects.get(entity=project_entity, is_current=True),
        created_by=request.user,
    )
```

- [ ] **Step 2: Update `ConfigSubmitAPI.py`**

Change:
```python
from pipes.catalog.models import CatalogEntry
```
to:
```python
from pipes.catalog.models import CatalogItem
```

Find any `CatalogEntry.objects.create(...)` call in this file and update to `CatalogItem.objects.create(...)` removing `catalog_version` and `is_public` args, changing `published_by` to `created_by`.

- [ ] **Step 3: Update `catalog-model-detail.html` and `catalog-dataset-detail.html`**

In both templates, find the Record Info card body and replace `published_by`/`published_at`/`catalog_version`/`is_public` references with `created_by`/`created_at`:

In the Record Info card (`<div class="card-body small">`):
```html
<p class="text-muted mb-1">Created by</p>
<p class="mb-2">{% if entry.created_by %}{{ entry.created_by.get_full_name|default:entry.created_by.email }}{% else %}—{% endif %}</p>
<p class="text-muted mb-1">Created</p>
<p class="mb-0">{{ entry.created_at|date:"Y-m-d" }}</p>
```

Also remove the visibility badge from the page header (the `{% if entry.is_public %}` block) — visibility is now a `Catalog` concept, not per-item. Remove the `{% if entry.is_public %}` / `{% else %}` badge from the `d-flex align-items-center gap-2 mb-1` div in the header.

- [ ] **Step 4: Update `catalog.html` — remove `entry.is_public` badges**

In the recent models loop (around line 105) remove:
```html
{% if entry.is_public %}
  <span class="catalog-public-badge">Public</span>
{% endif %}
```

Do the same in the recent datasets loop (around line 163).

Also update the ordering in both loops from `order_by('-published_at')` — this is handled in the view already (Task 3 Step 1), but verify the template doesn't hardcode any ordering.

- [ ] **Step 5: Update `catalog-model-list.html` — remove `entry.is_public` badge**

Find `{% if entry.is_public %}` in this template (around line 85) and remove the entire if/badge block.

- [ ] **Step 6: Update `catalog-dataset-list.html` — remove `entry.is_public` badge**

Find `{% if entry.is_public %}` in this template (around line 90) and remove the entire if/badge block.

- [ ] **Step 7: Run Django check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 8: Commit**

```bash
git add pipes/config/views/ConfigRecordUpdateView.py pipes/config/apis/ConfigSubmitAPI.py
git add pipes/catalog/templates/
git commit -m "feat: update config ingest helper and catalog templates for CatalogItem"
```

---

### Task 5: Rewrite catalog tests

**Files:**
- Modify: `pipes/catalog/tests/test_catalog_view.py`
- Modify: `pipes/catalog/tests/test_catalog_model_list_view.py`
- Modify: `pipes/catalog/tests/test_catalog_dataset_list_view.py`
- Modify: `pipes/catalog/tests/test_catalog_model_detail_view.py`
- Modify: `pipes/catalog/tests/test_catalog_dataset_detail_view.py`

**Interfaces:**
- Consumes: `CatalogItem`, `Catalog`, `CatalogGroup` (Task 1); `get_visible_catalog_items` (Task 2)

The new visibility model: items are visible only when they belong to a `Catalog` the user can see (public catalog, or direct/group binding on the `Catalog`), OR the user has a direct `UserResourceBinding` on the item's entity (publisher auto-binding).

- [ ] **Step 1: Rewrite `test_catalog_view.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_entity(kind, name, user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': 'desc'},
    )
    return e, ev


def make_item(entity, entity_version, user=None):
    return CatalogItem.objects.create(
        entity=entity, entity_version=entity_version, created_by=user,
    )


def make_catalog(name, is_public=False, items=None, user=None):
    cat = Catalog.objects.create(name=name, is_public=is_public, created_by=user)
    if items:
        cat.items.set(items)
    return cat


class CatalogViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_for_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_for_logged_in_user(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_items_in_public_catalog(self):
        e, ev = make_catalog_entity('catalog_model', 'pub_model')
        item = make_item(e, ev)
        make_catalog('Public Cat', is_public=True, items=[item])

        e2, ev2 = make_catalog_entity('catalog_model', 'priv_model')
        item2 = make_item(e2, ev2)
        make_catalog('Private Cat', is_public=False, items=[item2])

        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)
        self.assertNotIn(item2.pk, pks)

    def test_anonymous_cannot_see_unlisted_item(self):
        e, ev = make_catalog_entity('catalog_model', 'unlisted')
        item = make_item(e, ev)  # no catalog

        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertNotIn(item.pk, pks)

    def test_user_sees_item_in_public_catalog(self):
        e, ev = make_catalog_entity('catalog_model', 'pub')
        item = make_item(e, ev)
        make_catalog('Public', is_public=True, items=[item])

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_sees_item_via_direct_catalog_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'priv')
        item = make_item(e, ev)
        cat = make_catalog('Private', is_public=False, items=[item])
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=cat.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_sees_item_via_group_catalog_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'grp')
        item = make_item(e, ev)
        cat = make_catalog('GroupCat', is_public=False, items=[item])
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=cat.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_sees_own_unlisted_item_via_entity_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'mine')
        item = make_item(e, ev, user=self.user)  # no catalog
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_cannot_see_unlisted_item_without_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'hidden')
        make_item(e, ev)  # no catalog, no binding

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertEqual(len([pk for pk in pks if pk]), 0)

    def test_context_has_stat_counts(self):
        e, ev = make_catalog_entity('catalog_model', 'm1')
        item1 = make_item(e, ev)
        e2, ev2 = make_catalog_entity('catalog_dataset', 'd1')
        item2 = make_item(e2, ev2)
        make_catalog('Public', is_public=True, items=[item1, item2])

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_models'], 1)
        self.assertEqual(response.context['total_datasets'], 1)
        self.assertEqual(response.context['total_entries'], 2)
```

- [ ] **Step 2: Rewrite `test_catalog_model_list_view.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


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
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


class CatalogModelListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_model_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_sees_items_in_public_catalog(self):
        _, _, pub = make_catalog_model('pub_model')
        _, _, priv = make_catalog_model('priv_model')
        make_public_catalog([pub])

        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_type_filter(self):
        _, _, m1 = make_catalog_model('m1', type_val='Capacity Expansion')
        _, _, m2 = make_catalog_model('m2', type_val='Production Cost')
        make_public_catalog([m1, m2])

        response = self.client.get(self.url + '?type=Capacity+Expansion')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(m1.pk, pks)
        self.assertNotIn(m2.pk, pks)
        self.assertEqual(response.context['active_type'], 'Capacity Expansion')

    def test_no_filter_shows_all_visible(self):
        _, _, m1 = make_catalog_model('m1', type_val='Capacity Expansion')
        _, _, m2 = make_catalog_model('m2', type_val='Production Cost')
        _, _, m3 = make_catalog_model('m3', type_val='Capacity Expansion')
        make_public_catalog([m1, m2, m3])

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_count'], 3)
        self.assertEqual(response.context['filtered_count'], 3)

    def test_all_types_populated(self):
        _, _, cap = make_catalog_model('m1', type_val='Capacity Expansion')
        _, _, prod = make_catalog_model('m2', type_val='Production Cost')
        make_public_catalog([cap, prod])

        response = self.client.get(self.url)
        self.assertIn('Capacity Expansion', response.context['all_types'])
        self.assertIn('Production Cost', response.context['all_types'])

    def test_entries_sorted_alphabetically(self):
        _, _, m1 = make_catalog_model('m1', type_val='Capacity Expansion')
        _, _, m2 = make_catalog_model('m2', type_val='Production Cost')
        make_public_catalog([m1, m2])

        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names, sorted(names, key=str.lower))

    def test_user_sees_private_item_via_entity_binding(self):
        e, _, item = make_catalog_model('private_m', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_filtered_count_reflects_filter(self):
        _, _, m1 = make_catalog_model('m1', type_val='Capacity Expansion')
        _, _, m2 = make_catalog_model('m2', type_val='Production Cost')
        make_public_catalog([m1, m2])

        response = self.client.get(self.url + '?type=Capacity+Expansion')
        self.assertEqual(response.context['filtered_count'], 1)
        self.assertEqual(response.context['total_count'], 2)

    def test_alphabetical_sort_zebra_apple(self):
        _, _, z = make_catalog_model('zebra')
        _, _, a = make_catalog_model('apple')
        make_public_catalog([z, a])

        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names[0], 'apple')
        self.assertEqual(names[1], 'zebra')
```

- [ ] **Step 3: Rewrite `test_catalog_dataset_list_view.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset(name, data_format='parquet', user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'description': f'Description of {name}',
            'data_format': data_format,
            'version': '1.0',
        },
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


class CatalogDatasetListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_dataset_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_sees_items_in_public_catalog(self):
        _, _, pub = make_catalog_dataset('pub_ds')
        _, _, priv = make_catalog_dataset('priv_ds')
        make_public_catalog([pub])

        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_format_filter(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([d1, d2])

        response = self.client.get(self.url + '?format=parquet')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(d1.pk, pks)
        self.assertNotIn(d2.pk, pks)
        self.assertEqual(response.context['active_format'], 'parquet')

    def test_no_filter_shows_all_visible(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        _, _, d3 = make_catalog_dataset('d3', data_format='parquet')
        make_public_catalog([d1, d2, d3])

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_count'], 3)
        self.assertEqual(response.context['filtered_count'], 3)

    def test_all_formats_populated(self):
        _, _, pq = make_catalog_dataset('d1', data_format='parquet')
        _, _, csv = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([pq, csv])

        response = self.client.get(self.url)
        self.assertIn('parquet', response.context['all_formats'])
        self.assertIn('csv', response.context['all_formats'])

    def test_filtered_count_vs_total(self):
        _, _, d1 = make_catalog_dataset('d1', data_format='parquet')
        _, _, d2 = make_catalog_dataset('d2', data_format='csv')
        make_public_catalog([d1, d2])

        response = self.client.get(self.url + '?format=parquet')
        self.assertEqual(response.context['filtered_count'], 1)
        self.assertEqual(response.context['total_count'], 2)

    def test_user_sees_private_item_via_entity_binding(self):
        e, _, item = make_catalog_dataset('private_ds', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_alphabetical_sort(self):
        _, _, z = make_catalog_dataset('zebra')
        _, _, a = make_catalog_dataset('apple')
        make_public_catalog([z, a])

        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names[0], 'apple')
        self.assertEqual(names[1], 'zebra')
```

- [ ] **Step 4: Rewrite `test_catalog_model_detail_view.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_model_entry(name, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items, user=None):
    cat = Catalog.objects.create(name='Public', is_public=True, created_by=user)
    cat.items.set(items)
    return cat


class CatalogModelDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_login_required(self):
        e, ev, item = make_catalog_model_entry('m1', user=self.user)
        make_public_catalog([item])
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_view_own_unlisted_item(self):
        e, ev, item = make_catalog_model_entry('m1', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_can_view_item_in_public_catalog(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_cannot_view_unlisted_item_without_binding(self):
        _, _, item = make_catalog_model_entry('priv')
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_context_has_meta(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertIn('meta', response.context)
        self.assertEqual(response.context['meta']['name'], 'pub')

    def test_is_admin_false_for_non_admin(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertFalse(response.context.get('is_admin', False))

    def test_admin_can_delete(self):
        e, _, item = make_catalog_model_entry('to_delete', user=self.user)
        make_public_catalog([item], user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CatalogItem.objects.filter(pk=item.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, item = make_catalog_model_entry('nodelete')
        make_public_catalog([item])
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 5: Rewrite `test_catalog_dataset_detail_view.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset_entry(name, user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': 'desc', 'data_format': 'parquet', 'version': '1.0'},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items, user=None):
    cat = Catalog.objects.create(name='Public', is_public=True, created_by=user)
    cat.items.set(items)
    return cat


class CatalogDatasetDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_login_required(self):
        e, ev, item = make_catalog_dataset_entry('d1', user=self.user)
        make_public_catalog([item])
        url = reverse('catalog_dataset_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_view_own_unlisted_item(self):
        e, ev, item = make_catalog_dataset_entry('d1', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_can_view_item_in_public_catalog(self):
        _, _, item = make_catalog_dataset_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_cannot_view_unlisted_item_without_binding(self):
        _, _, item = make_catalog_dataset_entry('priv')
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_context_has_meta(self):
        _, _, item = make_catalog_dataset_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertIn('meta', response.context)
        self.assertEqual(response.context['meta']['name'], 'pub')

    def test_admin_can_delete(self):
        e, _, item = make_catalog_dataset_entry('to_delete', user=self.user)
        make_public_catalog([item], user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CatalogItem.objects.filter(pk=item.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, item = make_catalog_dataset_entry('nodelete')
        make_public_catalog([item])
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 6: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all tests pass, 0 errors, 0 failures.

- [ ] **Step 7: Run full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass (1 known pre-existing error in `pipes.config.ConfigRecordListViewTest` — unrelated to this work).

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/tests/
git commit -m "test: rewrite catalog tests for CatalogItem + Catalog visibility model"
```

---

### Task 6: Fix get_visible_catalog_items import and final verification

**Files:**
- Modify: `pipes/catalog/utils.py` — clean up the duplicate import introduced in Task 2

The `utils.py` written in Task 2 has a redundant import block inside the function. Clean it up.

- [ ] **Step 1: Replace `pipes/catalog/utils.py` with the clean version**

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import Catalog, CatalogItem
from pipes.domain.models import Entity


def get_visible_catalog_items(user, kind):
    """Return CatalogItem queryset visible to user for the given entity kind."""
    base_qs = CatalogItem.objects.filter(entity__kind=kind)

    if not user.is_authenticated:
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_entity = ContentType.objects.get_for_model(Entity)

    direct_catalog_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_catalog,
    ).values_list('object_id', flat=True)

    group_catalog_ids = GroupResourceBinding.objects.filter(
        content_type=ct_catalog,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    direct_entity_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_entity,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__is_public=True) |
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()
```

- [ ] **Step 2: Run full test suite one final time**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass (1 known pre-existing error only).

- [ ] **Step 3: Run Django system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/utils.py
git commit -m "refactor: clean up get_visible_catalog_items imports"
```
