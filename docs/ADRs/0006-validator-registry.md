# ADR 0006 — Validator Registry

**Date:** 2026-05-19
**Updated:** 2026-05-20 (full design after brainstorm review: unified BaseValidator,
nested config structure, ValidationResult contract, schema-generated template skeletons,
split sync commands, FK backfill strategy, pipes.intake.contrib namespace,
registry app removed — models merged into intake app)
**Status:** Accepted

---

## Context

`configloader` validates incoming TOML/JSON/YAML config files via `ConfigValidator`
(`pipes/configloader/validator.py`). The validator currently dispatches on the top-level
`type` field with a hardcoded `if/elif` chain. Adding a new config type requires editing
`ConfigValidator` directly, and there is no mechanism for third-party contributors to supply
their own validation logic.

Two additional needs drove this design:

1. **Cross-entity validation.** Config files may contain data for multiple entity levels at
   once (Project + Phases + Models + …). Validation must enforce parent-child constraints
   (e.g. model dates must fall within the parent phase's date range) during config intake.

2. **Contrib validators.** PIPES is open-source. Teams using PIPES may need metadata schemas
   and validation rules that differ from the PIPES defaults. Contributors should be able to
   add validators by submitting a PR, and admins should be able to activate/deactivate them
   from the Django admin without code changes.

Update validation (impact analysis across the entity chain with DB actuals, highlighting
affected nodes in the ReactFlow diagram) is out of scope for this ADR and will be addressed
in a future ADR.

---

## Decision

### 1. File Layout

The `pipes/registry` Django app is removed. `ValidatorEntry` and `ConfigTemplate` models
move into the existing `pipes/intake` app, which already owns provenance tracking
(`IntakeRecord`). All Pydantic schemas and validator classes move out of their domain apps
into `pipes/intake/contrib/`, a plain Python package that follows the `django.contrib`
convention. Domain apps (`project`, `phase`, `model`, etc.) become thin — Django ORM models,
migrations, views, and templates only.

```
pipes/
├── common/
│   └── validator.py              # BaseValidator ABC, ValidationContext, ValidationResult
│
├── project/                      # Django ORM only — model, migrations, views, templates
├── phase/                        # Django ORM only
├── model/                        # Django ORM only
├── modelrun/                     # Django ORM only
├── dataset/                      # Django ORM only
├── task/                         # Django ORM only
│
├── configloader/                 # ConfigRecord, views, APIs — unchanged structurally
│   └── validator.py              # replaced by run_validation() dispatcher
│
└── intake/                       # IntakeRecord, ValidatorEntry, ConfigTemplate
    ├── models.py
    ├── admin.py
    ├── migrations/
    ├── management/
    │   └── commands/
    │       ├── sync_validators.py  # syncs registry.json files → ValidatorEntry rows
    │       └── sync_templates.py   # seeds built-in ConfigTemplate rows
    ├── views/
    │   ├── ValidatorListView.py    # GET /api/intake/validators/
    │   ├── TemplateListView.py     # GET /api/intake/templates/
    │   └── SkeletonView.py         # GET /api/intake/templates/<id>/skeleton/
    └── contrib/                   # plain Python package — no Django app machinery
        ├── default/               # PIPES built-in validator family
        │   ├── registry.json
        │   ├── DefaultValidator.py
        │   ├── schemas/
        │   │   ├── project/
        │   │   │   └── v1.py      # ProjectSchemaV1 (moved from pipes/project/schemas/)
        │   │   ├── phase/
        │   │   │   └── v1.py      # PhaseSchemaV1
        │   │   ├── model/
        │   │   │   └── v1.py
        │   │   ├── modelrun/
        │   │   │   └── v1.py
        │   │   ├── dataset/
        │   │   │   └── v1.py
        │   │   └── task/
        │   │       └── v1.py
        │   └── validators/
        │       ├── project/
        │       │   └── v1.py      # ProjectValidatorV1 (moved from pipes/project/validator.py)
        │       ├── phase/
        │       │   └── v1.py
        │       ├── model/
        │       │   └── v1.py
        │       ├── modelrun/
        │       │   └── v1.py
        │       ├── dataset/
        │       │   └── v1.py
        │       └── task/
        │           └── v1.py
        └── ifac/                  # example contrib family
            ├── registry.json
            ├── IfacValidator.py
            ├── schemas/
            │   ├── use_case/
            │   │   └── v1.py
            │   ├── tool/
            │   │   └── v1.py
            │   └── dataset/
            │       └── v1.py
            └── validators/
                ├── use_case/
                │   └── v1.py
                ├── tool/
                │   └── v1.py
                └── dataset/
                    └── v1.py
```

Import paths:
```python
# Default schemas and validators (current version)
from pipes.intake.contrib.default.schemas.project.v1 import ProjectSchemaV1
from pipes.intake.contrib.default.validators.project.v1 import ProjectValidatorV1

# Contrib schemas and validators
from pipes.intake.contrib.ifac.schemas.use_case.v1 import UseCaseSchemaV1
from pipes.intake.contrib.ifac.validators.use_case.v1 import UseCaseValidatorV1
```

`sync_validators` scans every subdirectory of `pipes/intake/contrib/` for a `registry.json`.
Adding a new validator family is a single new sibling directory under `contrib/` — no
changes to any other app required.

### 2. Unified `BaseValidator` in `pipes/common`

`common.BaseValidator` is the single base class for all validators — both entity-level
sub-validators and top-level composite validators. It gains a `context` parameter and
migrates `errors` from `List[Dict[str, Any]]` to `list[str]`.

```python
# pipes/common/validator.py

class BaseValidator(ABC):
    SCHEMA_CLASS: Type[BaseModel] = None

    def __init__(self, data: dict, context: "ValidationContext | None" = None):
        self.data = data
        self.context = context
        self.object: BaseModel | None = None
        self.errors: list[str] = []
        if not self.SCHEMA_CLASS:
            raise ValueError("SCHEMA_CLASS must be defined.")

    def validate(self) -> bool:
        self.errors.clear()
        try:
            self.object = self.SCHEMA_CLASS(**self.data)
        except ValidationError as e:
            for error in e.errors():
                self.errors.append(self._format_schema_validation_error(error))
            return False
        except Exception as e:
            self.errors.append(f"Schema validation error: {str(e)}")
            return False

        for name in dir(self):
            if name.startswith("_check_") and callable(getattr(self, name)):
                try:
                    getattr(self, name)()
                except Exception as e:
                    self.errors.append(f"{name}: {str(e)}")

        return len(self.errors) == 0

    def _add_error(self, field: str, message: str):
        self.errors.append(f"{field}: {message}")
```

`_format_schema_validation_error` already returns a string — no change needed there.
All existing sub-validators (`ProjectValidator`, `PhaseValidator`, etc.) inherit the change
automatically since they do not override `__init__`. The `str(e) if not isinstance(e, str)`
coercion in `configloader/validator.py` is removed.

The separate `BaseValidator` Protocol previously proposed for `pipes/registry/validators/base.py`
is dropped — `common.BaseValidator` serves as the single contract.

### 3. `ValidationContext`

Carries parent-validated data top-down through the entity chain during intake.

```python
# pipes/common/validator.py

@dataclass
class ValidationContext:
    # Validated sub-validator instances from parent sections, keyed by section name.
    # e.g. {"project": <ProjectValidator>, "phase": <PhaseValidator>}
    # Sub-validators use this to check their fields fall within parent bounds.
    parent_data: dict = field(default_factory=dict)
```

Scoped to intake only. Update validation with DB actuals is deferred to a future ADR.

### 4. `ValidationResult`

Top-level validators return a `ValidationResult` rather than exposing ad-hoc attributes.
The submit path reads from `result.resources` and `result.flags` — it never accesses
validator internals directly.

```python
# pipes/common/validator.py

@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    resources: dict
    # Validated domain objects the submit path needs to create DB records.
    # DefaultValidator populates:
    #   "project": ProjectSchemaV1 instance
    #   "phases":  list of {"phase": PhaseSchemaV1, "models": [...], ...}
    # Contrib validators document their own keys in their registry.json description.

    flags: dict
    # Behavioural flags for the submit path.
    # DefaultValidator populates:
    #   "is_catalog": bool        — True if type="catalog"
    #   "is_append_mode": bool    — True if project_id is present in the config
    #   "project_id": str | None  — target project for append mode
```

### 5. Config File Structure (Nested)

Multi-entity configs use a nested structure. Child entities are arrays nested under their
parent. This makes the parent–child relationship explicit and eliminates reference fields.

```toml
type = "project"

[project]
name = "Solar Integration Study"
scheduled_start = "2026-01-01"
scheduled_end = "2026-12-31"

[[project.phases]]
name = "Phase 1"
start_date = "2026-01-01"
end_date = "2026-06-30"

  [[project.phases.models]]
  name = "Model A"
  scheduled_start = "2026-01-15"
  scheduled_end = "2026-06-15"

[[project.phases]]
name = "Phase 2"
start_date = "2026-07-01"
end_date = "2026-12-31"
```

JSON and YAML follow the same nested structure. `DefaultValidator` traverses the tree
recursively rather than iterating a flat chain.

### 6. `DefaultValidator` — Recursive Composite

`DefaultValidator` traverses the nested config structure, validating each entity level in
order and passing the parent validator instance as context so child validators can check
bounds against the already-validated parent.

```python
# pipes/intake/contrib/default/DefaultValidator.py

from pipes.intake.contrib.default.validators.project import ProjectValidator
from pipes.intake.contrib.default.validators.phase import PhaseValidator
from pipes.intake.contrib.default.validators.model import ModelValidator
from pipes.common.validator import ValidationContext, ValidationResult


class DefaultValidator:

    def __init__(self, data: dict, context: ValidationContext | None = None):
        self.data = data
        self.context = context or ValidationContext()
        self.errors: list[str] = []
        self.result: ValidationResult | None = None

    def validate(self) -> bool:
        self.errors.clear()
        resources = {}
        flags = {
            "is_catalog": self.data.get("type") == "catalog",
            "is_append_mode": bool(self.data.get("project_id")),
            "project_id": self.data.get("project_id"),
        }

        project_data = self.data.get("project")
        if not project_data:
            self.errors.append("'project' section is required.")
            self.result = ValidationResult(ok=False, errors=self.errors,
                                           resources={}, flags=flags)
            return False

        project_v = ProjectValidator(project_data)
        if not project_v.validate():
            self.errors.extend(f"[project] {e}" for e in project_v.errors)
            self.result = ValidationResult(ok=False, errors=self.errors,
                                           resources={}, flags=flags)
            return False

        resources["project"] = project_v.object
        ctx = ValidationContext(parent_data={"project": project_v})

        phases = project_data.get("phases", [])
        validated_phases = []
        for i, phase_data in enumerate(phases):
            phase_v = PhaseValidator(phase_data, context=ctx)
            if not phase_v.validate():
                self.errors.extend(f"[phases[{i}]] {e}" for e in phase_v.errors)
                self.result = ValidationResult(ok=False, errors=self.errors,
                                               resources={}, flags=flags)
                return False

            phase_ctx = ValidationContext(parent_data={**ctx.parent_data, "phase": phase_v})
            models = phase_data.get("models", [])
            validated_models = []
            for j, model_data in enumerate(models):
                model_v = ModelValidator(model_data, context=phase_ctx)
                if not model_v.validate():
                    self.errors.extend(
                        f"[phases[{i}].models[{j}]] {e}" for e in model_v.errors
                    )
                    self.result = ValidationResult(ok=False, errors=self.errors,
                                                   resources={}, flags=flags)
                    return False
                validated_models.append(model_v.object)

            validated_phases.append({"phase": phase_v.object, "models": validated_models})

        resources["phases"] = validated_phases
        self.result = ValidationResult(ok=True, errors=[], resources=resources, flags=flags)
        return True
```

The same pattern extends to `model_run`, `dataset`, and `task` levels.

### 7. `registry.json` Manifest

Each contrib directory contains a `registry.json` declaring its `ValidatorEntry` row.
The `type_key` is stable and must not be renamed once deployed — a rename is treated as a
remove + add, deactivating existing FK references on `ConfigRecord`.

```json
{
  "type_key": "default",
  "display_name": "Default Validator",
  "description": "PIPES built-in composite validator. Validates nested entity sections top-down.",
  "python_path": "pipes.intake.contrib.default.DefaultValidator.DefaultValidator",
  "is_builtin": true,
  "version": "1.0.0"
}
```

Contrib example (`intake/contrib/ifac/registry.json`):

```json
{
  "type_key": "ifac",
  "display_name": "IFAC Validator",
  "description": "Validator contributed by the IFAC modeling team.",
  "python_path": "pipes.intake.contrib.ifac.IfacValidator.IfacValidator",
  "is_builtin": false,
  "version": "0.1.0"
}
```

### 8. `sync_validators` Management Command

Scans every subdirectory of `pipes/intake/contrib/` for a `registry.json`.

| Situation | Action |
|---|---|
| `type_key` not in DB | `CREATE` row, `is_active=True` |
| `type_key` exists in DB | `UPDATE` `display_name`, `description`, `python_path`, `version` |
| `is_active` field | Never touched by sync — admin owns it |
| `type_key` in DB but absent from all `registry.json` files | `UPDATE is_active=False`; warn with count of referencing `ConfigRecord`s |
| No rows are ever deleted | Preserves FK integrity on `ConfigRecord.validator` |

Run at deploy time: `python manage.py sync_validators`

### 9. `ValidatorEntry` DB Model

Lives in `pipes/intake/models.py`.

```python
class ValidatorEntry(models.Model):
    type_key     = CharField(max_length=100, unique=True)
    display_name = CharField(max_length=200)
    description  = TextField(blank=True)
    python_path  = CharField(max_length=500)
    is_active    = BooleanField(default=True)
    is_builtin   = BooleanField(default=True)
    version      = CharField(max_length=50, blank=True)
    created_at   = DateTimeField(auto_now_add=True)
    updated_at   = DateTimeField(auto_now=True)

    def load_class(self):
        module_path, class_name = self.python_path.rsplit(".", 1)
        return getattr(importlib.import_module(module_path), class_name)

    class Meta:
        ordering = ["display_name"]
```

### 10. `ConfigRecord.validator` FK

`ConfigRecord` gains a nullable FK to `ValidatorEntry`. Nullable only to handle records
that predate the registry feature — the migration backfills them to the `default` entry.
The UI form requires a validator selection; a `ConfigRecord` with `validator=NULL` is a
legacy record, not a valid new submission.

```python
class ConfigRecord(models.Model):
    ...
    validator = ForeignKey(
        "intake.ValidatorEntry",
        null=True,
        on_delete=models.SET_NULL,
        related_name="config_records",
    )
```

`on_delete=SET_NULL` is a safety net against direct DB manipulation. In practice,
`sync_validators` deactivates rather than deletes, so FKs always resolve.
The config detail page renders `"Default Validator (inactive)"` when `is_active=False`.

### 11. `ConfigTemplate` DB Model

Lives in `pipes/intake/models.py`. Templates serve two purposes:

1. **Constraint** — during validation, `DefaultValidator` checks that only the declared
   sections are present and required sections are not missing.
2. **Pre-fill** — the UI generates a skeleton at runtime by introspecting the Pydantic
   schema classes for each section in `sections`. No skeleton content is stored in the DB —
   skeletons are always consistent with the current schema code.

```python
class ConfigTemplate(models.Model):
    name        = CharField(max_length=200)
    validator   = ForeignKey(ValidatorEntry, on_delete=models.PROTECT)
    sections    = JSONField()
    # Ordered list of entity section names this template covers.
    # e.g. ["project", "phases", "models"]
    # Drives both validation constraints and runtime skeleton generation.
    description = TextField(blank=True)
    is_active   = BooleanField(default=True)
    is_builtin  = BooleanField(default=True)
    created_at  = DateTimeField(auto_now_add=True)
```

Built-in templates seeded by `sync_templates`:

| Template name | Sections | Validator |
|---|---|---|
| Full Project | project, phases, models, model_runs, datasets, tasks | default |
| Project + Phases | project, phases | default |
| Models Only | models | default |
| Model Runs Only | model_runs | default |

### 12. `sync_templates` Management Command

Seeds built-in `ConfigTemplate` rows. Separate from `sync_validators` — templates change
independently of validator registration.

| Situation | Action |
|---|---|
| Template name not in DB | `CREATE` row |
| Template name exists, `is_builtin=True` | `UPDATE` `sections`, `description`, `validator` |
| Template name exists, `is_builtin=False` | No change — admin-created templates not overwritten |
| `is_active` field | Never touched by sync — admin owns it |

Run at deploy time: `python manage.py sync_templates`

### 13. Skeleton Generation

`GET /api/intake/templates/<id>/skeleton/?format=toml`

Generates a skeleton config at runtime from the Pydantic schema classes for each section
in `ConfigTemplate.sections`. Skeletons are never stored — they are always derived from
current schema code, so they cannot become stale when a schema field is added or renamed.

```python
# pipes/intake/views/SkeletonView.py

SECTION_SCHEMAS = {
    "project":    "pipes.intake.contrib.default.schemas.project.v1.ProjectSchemaV1",
    "phases":     "pipes.intake.contrib.default.schemas.phase.v1.PhaseSchemaV1",
    "models":     "pipes.intake.contrib.default.schemas.model.v1.ModelSchemaV1",
    "model_runs": "pipes.intake.contrib.default.schemas.modelrun.v1.ModelRunSchemaV1",
    "datasets":   "pipes.intake.contrib.default.schemas.dataset.v1.DatasetSchemaV1",
    "tasks":      "pipes.intake.contrib.default.schemas.task.v1.TaskSchemaV1",
}
# Build nested dict from field names, defaults, and type hints → serialize to requested format
```

### 14. UI Flow (Config Editor Page)

1. User opens config create/edit page.
2. **Validator** dropdown — populated from active `ValidatorEntry` rows via
   `GET /api/intake/validators/`. Required field; cannot submit without selecting one.
3. **Template** dropdown — filtered to active `ConfigTemplate` rows for the selected
   validator. Selecting a template requests a skeleton from `SkeletonView` and loads it
   into the CodeMirror editor.
4. User edits config content.
5. On **Save & Validate**: `configloader` calls `validator_entry.load_class()`, instantiates
   it with the parsed config data, calls `validate()`, reads `ValidationResult`.
6. On **Submit**: same validator re-run atomically; `result.resources` and `result.flags`
   drive resource creation.
7. `ConfigRecord` stores `validator` FK.

### 15. `configloader` Integration

`ConfigValidator` in `pipes/configloader/validator.py` is replaced by a thin dispatcher:

```python
# pipes/configloader/validator.py
from pipes.intake.models import ValidatorEntry
from pipes.common.validator import ValidationResult

def run_validation(data: dict, validator_entry: ValidatorEntry,
                   context=None) -> ValidationResult:
    cls = validator_entry.load_class()
    v = cls(data, context=context)
    v.validate()
    return v.result
```

Submit views and APIs read `result.ok`, `result.errors`, `result.resources`,
and `result.flags` — they never access validator internals directly.

### 16. Admin Controls

`ValidatorEntry` Django admin:
- `is_active` toggle — deactivating hides the validator from the UI dropdown.
- Read-only: `is_builtin`, `python_path`, `version`, `created_at`.
- List filter: `is_active`, `is_builtin`.
- Admins cannot create rows manually — all rows come from `sync_validators`.

`ConfigTemplate` Django admin:
- Full CRUD — admins can create custom templates beyond the built-in set.
- `is_active` toggle — hides a template from the UI template dropdown.
- `is_builtin` is read-only — built-in templates cannot be deleted, only deactivated.

---

## Consequences

- `pipes/registry` Django app is removed from `INSTALLED_APPS` and deleted.
- `ValidatorEntry` and `ConfigTemplate` models are added to `pipes/intake/models.py`;
  migrations required on the `intake` app.
- All Pydantic schemas and entity-level validators move from their domain apps
  (`pipes/project/schemas/`, `pipes/project/validator.py`, etc.) into
  `pipes/intake/contrib/default/schemas/` and `pipes/intake/contrib/default/validators/`.
  Domain apps become thin: Django ORM model + migrations + views + templates only.
- `common.BaseValidator` gains `context=None` parameter; `errors` migrates from
  `List[Dict]` to `list[str]`; `_add_error` flattens to `"field: message"` string.
  All existing sub-validators inherit the change with no modification required.
- `ConfigRecord` gains a nullable `validator` FK to `intake.ValidatorEntry`; migration
  backfills existing records to the `default` entry (if present) or leaves them NULL.
- `ConfigValidator` in `configloader` is replaced by `run_validation`; all call sites updated.
- `sync_validators` runs at deploy time scanning `pipes/intake/contrib/` for `registry.json`.
- `sync_templates` runs at deploy time seeding built-in `ConfigTemplate` rows.
- `type_key` values in `registry.json` are immutable once deployed — renames deactivate
  existing FK references.
- Contributors add a new validator family by creating a new sibling directory under
  `pipes/intake/contrib/` with `registry.json`, a top-level validator class, and
  `schemas/` + `validators/` subdirectories. No changes to any other app are needed.
- Update validation (DB actuals, impact analysis, ReactFlow highlighting) is deferred to a
  future ADR.
