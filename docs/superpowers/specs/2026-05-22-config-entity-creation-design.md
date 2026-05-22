# Config Entity Creation Design

**Date:** 2026-05-22
**Status:** Approved

---

## Overview

Wire the config submit path to create `Entity` + `EntityVersion` rows in `pipes/domain` and
populate `ConfigRecord.entities` M2M. Simultaneously relocate `ProjectSchemaV1` into the
`registry/default` family directory and consolidate `ConfigValidator` + `ProjectValidator`
into a single `DefaultValidator` in that same family.

**Scope:** Single-entity configs (`type=project`) only. Multi-entity configs (project +
phases + models with `EntityRelationship` rows) are deferred until Phase/Model schemas exist.

---

## Part 1 — Schema Relocation

`ProjectSchemaV1` moves from `pipes/project/schemas/v1.py` to
`pipes/registry/default/schemas/project/v1.py`.

`pipes/registry/default/schemas/__init__.py` exports `ProjectSchemaV1`.

`pipes/project/schemas/__init__.py` is updated to re-export `ProjectSchemaV1` from the new
location — a backwards-compat shim so the `Project` model's existing import keeps working
until the project app is deleted.

---

## Part 2 — Validator Relocation and Consolidation

`DefaultValidator` lives at `pipes/registry/default/validators/DefaultValidator.py`.

It absorbs the `ProjectValidator` logic inline — no separate `ProjectValidator` class. This
eliminates the `pipes/registry → pipes/project` import dependency.

`pipes/registry/default/validators/__init__.py` exports `DefaultValidator`.

`pipes/configs/validator.py` is deleted. `pipes/project/validator.py` is deleted.

**`DefaultValidator` interface** (unchanged from `ConfigValidator`):

```python
class DefaultValidator:
    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.errors: List[str] = []
        self.project: Optional[ProjectSchemaV1] = None
        self.is_append_mode: bool = False
        self.is_catalog: bool = False

    def validate(self) -> bool: ...
```

**All callers updated:**
- `pipes/configs/apis/ConfigSubmitAPI.py` — import `DefaultValidator`
- `pipes/configs/apis/ConfigValidateAPI.py` — import `DefaultValidator`
- `pipes/configs/views/ConfigRecordCreateView.py` — import `DefaultValidator`
- Any tests that import `ConfigValidator` or `ProjectValidator` — update imports

---

## Part 3 — Submit Path: Entity Creation

Both `ConfigSubmitAPI` and `ConfigRecordCreateView` replace the `Project.objects.create(...)`
block (and its `# TODO` comment) with:

```python
from pipes.domain.models import Entity, EntityVersion

entity = Entity.objects.create(
    family=config_record.family,
    kind='project',
    name=validator.project.name,
    created_by=user,
)
EntityVersion.objects.create(
    entity=entity,
    version=1,
    schema_version='v1',
    metadata=validator.project.model_dump(mode='json'),
    is_current=True,
    created_by=user,
)
config_record.entities.add(entity)
```

This runs inside the existing `transaction.atomic()` block in both submit paths. The
`Project` import is removed from both files. The blocks that created a `UserResourceBinding`
(Admin) and propagated `GroupResourceBinding`s from the `ConfigRecord` to the `Project` are
also removed — entity-level access control will be addressed in a future iteration.
`test_submit_api_bindings.py` is updated to remove `Project`-based binding assertions.

`ConfigValidateAPI` gets only an import update — no logic changes.

---

## Part 4 — No New Migrations

`Entity`, `EntityVersion`, and `ConfigRecord.entities` M2M all already exist in the
database. No migrations are required. All changes are in Python source files only.

---

## File Map

| File | Action |
|------|--------|
| `pipes/registry/default/schemas/project/v1.py` | Create — move `ProjectSchemaV1` here |
| `pipes/registry/default/schemas/project/__init__.py` | Create — export `ProjectSchemaV1` |
| `pipes/registry/default/schemas/__init__.py` | Modify — export `ProjectSchemaV1` |
| `pipes/project/schemas/__init__.py` | Modify — re-export shim from new location |
| `pipes/registry/default/validators/DefaultValidator.py` | Create — consolidate `ConfigValidator` + `ProjectValidator` |
| `pipes/registry/default/validators/__init__.py` | Modify — export `DefaultValidator` |
| `pipes/configs/validator.py` | Delete |
| `pipes/project/validator.py` | Delete |
| `pipes/configs/apis/ConfigSubmitAPI.py` | Modify — use `DefaultValidator`, create `Entity`/`EntityVersion`, remove `Project` |
| `pipes/configs/apis/ConfigValidateAPI.py` | Modify — import `DefaultValidator` |
| `pipes/configs/views/ConfigRecordCreateView.py` | Modify — use `DefaultValidator`, create `Entity`/`EntityVersion`, remove `Project` |
| `pipes/configs/tests/test_validator.py` | Modify — update imports |
| `pipes/configs/tests/test_submit_api.py` | Modify — assert `Entity` created, not `Project` |
| `pipes/configs/tests/test_submit_api_bindings.py` | Modify — remove `Project` references |

---

## Testing

- `DefaultValidator` gets its own test file at
  `pipes/registry/default/validators/tests/test_default_validator.py` covering: valid
  project config, missing `type`, invalid `type`, missing `project` section, date range
  validation.
- `test_submit_api.py` updated: assert `Entity.objects.filter(kind='project').exists()` and
  `ConfigRecord.entities.count() == 1` after a successful submit. Assert `Project` is no
  longer created.
- `test_submit_api_bindings.py` updated: remove any `Project`-based binding assertions.
- `ConfigRecordCreateView` submit path: existing integration test (if any) updated to assert
  `Entity` created.
