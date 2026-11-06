# Catalog / MyProject Separation Design

**Date:** 2026-06-09
**Status:** Approved

---

## Problem

`ConfigRecord` had a `scope = CharField(choices=['myproject','catalog'])` field encoding
section-names as DB values. Renaming the section (e.g. "myproject" → "workspace") would require a data migration.
More fundamentally, the design did not model how catalog entities are created or how
MyProject entities get published to the catalog.

---

## Core Concepts

**MyProject** (`/myproject/` in the URL, but the DB never stores this string):
- Where users actively create and manage entities (projects, models, datasets, etc.)
- Config submission creates `Entity + EntityVersion` rows
- No `CatalogEntry` is created on submit

**Catalog** (`/catalog/` in the URL, but the DB never stores this string):
- The published, discoverable layer — only entities with at least one `CatalogEntry` appear here
- Config submission creates `Entity + EntityVersion + CatalogEntry` in one atomic transaction
- Users can also publish an existing MyProject entity to catalog via a separate publish action

**Pull from catalog into MyProject**:
- Creates a new `Entity + EntityVersion(v1)` seeded from `CatalogEntry.entity_version.metadata`
- The copy is fully independent — no FK back to the catalog origin
- Supports the same entity being pulled into multiple projects by multiple users

---

## Data Model Changes

### `ConfigRecord` — replace `scope` with `is_catalog`

**Remove:**
```python
scope = CharField(max_length=10, choices=Scope.choices, default=Scope.MYSPACE)
```

**Add:**
```python
is_catalog = BooleanField(default=False, verbose_name='Is Catalog')
```

Set `True` when created from `/catalog/configs/create/`, `False` from `/myproject/configs/create/`.
The section URL determines the value — it is never derived from config file content.
No section name string ever enters the DB.

`ConfigRecord` does **not** gain a `kind` field — a single config may create entities of
many kinds (project, phase, model, dataset). Kinds are captured implicitly via the
`ConfigRecord.entities` M2M.

### `CatalogEntry` — implement (currently empty `models.py`)

```python
class CatalogEntry(models.Model):
    entity = ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_entries',
    )
    entity_version = ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_entries',
    )
    catalog_version = PositiveIntegerField()
    published_at    = DateTimeField(auto_now_add=True)
    published_by    = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    note            = TextField(blank=True)

    class Meta:
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']
        db_table = 'pipes_catalog_entries'
```

Deletion of `EntityVersion` is blocked (`PROTECT`) when a `CatalogEntry` references it,
consistent with ADR 0004 §12.

### `DefaultValidator` — strip catalog-specific logic

**Remove entirely:**
- `VALID_TYPES = ('project', 'catalog')`
- `self.is_catalog: bool`
- `_validate_catalog()` method
- The `type` field dispatch in `validate()`

**Replace with:** dispatch on `kind` (passed in from the view, validated against `FamilyKind`
before the validator is called).

```python
class DefaultValidator:
    def __init__(self, data: Dict[str, Any], kind: str):
        self.data = data
        self.kind = kind
        self.errors: List[str] = []
        # kind-specific parsed result stored as self.<kind>
```

Each kind maps to a Pydantic schema. Currently `kind='project'` maps to `ProjectSchemaV1`.
Adding a new kind (e.g. `model`, `dataset`) means adding a schema and a dispatch branch —
no structural changes to the validator framework.

**Call site update required:** existing call sites use `ValidatorClass(data)`. All call sites
in `config/views/`, `config/apis/`, and tests must be updated to `ValidatorClass(data, kind)`.

---

## `(family, kind)` Validation

Before calling the validator, the view validates that `kind` is registered:

```python
from pipes.family.models import FamilyKind

def _validate_kind(family: str, kind: str) -> bool:
    return FamilyKind.objects.filter(family__name=family, kind=kind).exists()
```

If the `(family, kind)` pair is not in `FamilyKind`, the view returns a validation error
before any entity is created. This is the single source of truth for valid kinds — no
hardcoded lists in validators or views.

---

## Config Submit Paths

### MyProject submit (`is_catalog=False`)

Atomic transaction:
1. Parse and validate config content against `(family, kind)` schema
2. Create `Entity(family, kind, name)` for each entity in the validated tree
3. Create `EntityVersion(v1, metadata=...)` for each entity
4. Create `EntityRelationship` rows for the entity tree structure
5. Add all created entities to `ConfigRecord.entities` M2M
6. Create `UserResourceBinding(Admin)` for the submitter on each created `Entity`
7. Set `ConfigRecord.status = SUBMITTED`

### Catalog submit (`is_catalog=True`)

A catalog config describes a **single entity** (e.g. one model or one dataset). It does not
describe a project hierarchy — the config TOML has one top-level entity block.

Same as MyProject submit steps 1–4 for that single entity, plus:

5. Create `CatalogEntry(entity=entity, entity_version=v1, catalog_version=1, published_by=submitter)`

Everything in one atomic transaction. The entity is immediately in the catalog.

---

## Catalog Entity Listing

`/catalog/entities/<family>/<kind>/` queries entities that have at least one `CatalogEntry`:

```python
Entity.objects.filter(
    family=family,
    kind=kind,
    catalog_entries__isnull=False,
).distinct()
```

No `is_catalog` field on `Entity` — catalog membership is determined entirely by the
presence of a `CatalogEntry`.

---

## Publish MyProject Entity to Catalog

A separate publish action (UI deferred, design here for completeness):

```python
with transaction.atomic():
    latest_version = entity.current_version
    next_catalog_version = (
        CatalogEntry.objects.filter(entity=entity)
        .aggregate(Max('catalog_version'))['catalog_version__max'] or 0
    ) + 1
    CatalogEntry.objects.create(
        entity=entity,
        entity_version=latest_version,
        catalog_version=next_catalog_version,
        published_by=request.user,
    )
```

---

## Pull from Catalog into MyProject

```python
with transaction.atomic():
    catalog_entry = get_object_or_404(CatalogEntry, pk=entry_pk)
    source_metadata = catalog_entry.entity_version.metadata
    source_entity   = catalog_entry.entity

    new_entity = Entity.objects.create(
        family=source_entity.family,
        kind=source_entity.kind,
        name=source_entity.name,
        created_by=request.user,
    )
    EntityVersion.objects.create(
        entity=new_entity,
        version=1,
        schema_version=catalog_entry.entity_version.schema_version,
        metadata=source_metadata,
        is_current=True,
        created_by=request.user,
    )
    admin_role = AccessRole.objects.get(name='Admin')
    UserResourceBinding.objects.create(
        user=request.user,
        content_type=ContentType.objects.get_for_model(Entity),
        object_id=new_entity.pk,
        role=admin_role,
    )
```

The MyProject copy is fully independent. No FK back to `CatalogEntry`. Users may pull the
same catalog entity into multiple projects — each pull creates a new independent `Entity`.

---

## `ConfigRecordListView` Filter

```python
def get_queryset(self):
    section = _section_from_request(self.request)
    is_catalog = (section == 'catalog')
    accessible_ids = UserResourceBinding.objects.filter(
        user=self.request.user,
        content_type=ContentType.objects.get_for_model(ConfigRecord),
    ).values_list('object_id', flat=True)
    return ConfigRecord.objects.filter(
        pk__in=accessible_ids,
        is_catalog=is_catalog,
    ).distinct().order_by('-created_at')
```

---

## Migration Plan

1. Add `is_catalog = BooleanField(default=False)` to `ConfigRecord` — new migration
2. Remove `scope` field from `ConfigRecord` — new migration (drop column)
3. Implement `CatalogEntry` model in `pipes/catalog/models.py` — new migration
4. Strip `DefaultValidator` of `is_catalog` / `type` dispatch logic
5. Update `ConfigRecordCreateView` submit paths — MyProject vs catalog branch
6. Update `ConfigRecordListView.get_queryset` — filter by `is_catalog`
7. Add `FamilyKind` validation helper `_validate_kind(family, kind)` in config views
8. Update tests: `test_validator.py`, `test_default_validator.py`

---

## What This Design Does NOT Change

- `Entity`, `EntityVersion`, `EntityRelationship` — no new fields
- `Entity.is_public` — unrelated (controls anonymous/public internet access)
- `Entity.is_active` — unrelated
- Access control (RBAC) — unchanged; `CatalogEntry` does not participate in access control
- Config file format — no `type` field, no `scope` field; just `family`, `kind`, and the entity data block
