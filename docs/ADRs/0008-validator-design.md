# ADR 0008 — Validator Design

**Date:** 2026-06-10
**Updated:** 2026-10-07 — schema classes renamed to drop the `V1` suffix (`ProjectSchema`, `ProjectRunSchema`, `ModelSchema`, `TeamSchema`, etc.)
**Status:** Accepted

---

## Context

The `default` family config format has evolved to support multiple kinds in a single
file — `[project]`, `[[project_runs]]`, `[[project_runs.models]]`, and `[[teams]]` —
each of which maps to its own `Entity` record on submission (ADR 0005, ADR 0007).

The original `DefaultValidator` only handled `kind='project'` and had no structure for
multi-kind validation, intra-kind domain rules, or cross-kind constraints. A new design
is needed that is:

- **Fail-fast** — stops at the first failure, top-down through the kind hierarchy
- **Two-layered** — Pydantic schema validation first, then domain/business rule checks
- **Extensible** — adding a new kind or rule is purely additive, no structural changes

---

## Decision

### 1. File Structure

```
pipes/family/contrib/default/validators/
├── __init__.py              # exports all validators
├── DefaultValidator.py      # orchestrator (not a BaseValidator subclass)
├── ProjectValidator.py
├── ProjectRunValidator.py
├── ModelValidator.py
├── ModelRunValidator.py
├── DatasetValidator.py
├── TaskValidator.py
├── TeamValidator.py
├── CatalogModelValidator.py
└── CatalogDatasetValidator.py

pipes/family/common/
└── validators.py            # BaseValidator (updated)
```

`__init__.py` exports:
```python
from .DefaultValidator import DefaultValidator
from .ProjectValidator import ProjectValidator
from .ProjectRunValidator import ProjectRunValidator
from .ModelValidator import ModelValidator
from .TeamValidator import TeamValidator
```

---

### 2. BaseValidator Changes

Two changes from the original:

1. `CHECK_PREFIX` renamed to `VALIDATE_PREFIX = '_validate_'`
2. `__init__` gains an optional `context: dict` parameter for parent data injection
3. `self.object` renamed to `self.instance` (avoids shadowing Python built-in)

```python
class BaseValidator(ABC):
    VALIDATE_PREFIX = '_validate_'
    SCHEMA_CLASS: Type[BaseModel] = None

    def __init__(self, data: dict, context: dict | None = None):
        self.data = data
        self.context = context or {}
        self.instance: BaseModel | None = None
        self.errors: list = []

    def validate(self) -> bool:
        self.errors.clear()
        try:
            self.instance = self.SCHEMA_CLASS(**self.data)
        except ValidationError as e:
            for error in e.errors():
                self.errors.append(self._format_schema_validation_error(error))
            return False
        except Exception as e:
            self.errors.append(f'Schema validation error: {str(e)}')
            return False

        for name in sorted(dir(self)):
            if name.startswith(self.VALIDATE_PREFIX):
                getattr(self, name)()

        return len(self.errors) == 0
```

Sub-validators add domain checks as `_validate_*` methods. `VALIDATE_PREFIX` ensures
auto-discovery runs them all after Pydantic validation succeeds.

---

### 3. Sub-Validators

Each kind has its own sub-validator extending `BaseValidator`. It sets `SCHEMA_CLASS`
and adds `_validate_*` methods for intra-kind domain rules. `self.context` carries
validated parent objects for containment checks.

```python
class ProjectValidator(BaseValidator):
    SCHEMA_CLASS = ProjectSchema

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error('scheduled_start', 'Start date must be before end date.')


class ProjectRunValidator(BaseValidator):
    SCHEMA_CLASS = ProjectRunSchema

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error('scheduled_start', 'Start date must be before end date.')


class ModelValidator(BaseValidator):
    SCHEMA_CLASS = ModelSchema

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error('scheduled_start', 'Start date must be before end date.')


class TeamValidator(BaseValidator):
    SCHEMA_CLASS = TeamSchema
    # no _validate_* methods yet
```

---

### 4. DefaultValidator — Orchestrator

`DefaultValidator` is **not** a `BaseValidator` subclass. It owns:

- Sequencing and fail-fast ordering across kinds
- `validated_data` dict accumulating validated Pydantic instances
- `operation_mode` to distinguish create vs. update (`'create'` or `'update'`)
- Cross-kind domain rules as `_validate_*` methods, called explicitly in `validate()`

```python
class DefaultValidator:

    def __init__(self, data: dict, kind: str):
        self.data = data
        self.kind = kind
        self.errors: list = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: dict = {
            'project':       None,
            'project_runs':  [],
            'models':        [],
            'model_runs':    [],
            'datasets':      [],
            'tasks':         [],
            'teams':         [],
        }

    def validate(self) -> bool:
        self.errors.clear()
        if not self._validate_project(): return False
        if not self._validate_project_runs(): return False
        if not self._validate_teams(): return False
        if not self._validate_run_dates_within_project(): return False
        if not self._validate_model_dates_within_run(): return False
        return True
```

**Fail-fast sequencing:**
- `[project]` validated first; all subsequent validation depends on it
- `[[project_runs]]` validated one at a time; stops at the first failing run
- Within each run, `[[project_runs.models]]` validated one at a time; stops at first failure
- `[[teams]]` validated one at a time after all runs pass
- Cross-kind rules only run if all sub-validators passed

**`validated_data` accumulation:**
Each private `_validate_<kind>()` method instantiates the appropriate sub-validator,
passes a `context` dict with the validated parent, and on success appends the
`instance` to `validated_data`.

**Cross-kind rules (Create only, for now):**

| Method | Rule |
|--------|------|
| `_validate_run_dates_within_project` | Each run's date range must fall within the project's date range |
| `_validate_model_dates_within_run` | Each model's date range must fall within its run's date range |

Update-specific cross-kind rules are implemented in ADR 0015 via `DateContainmentWorkflow`
in `pipes/domain/impact.py` — a DAG-walk impact analyzer separate from this validator.

---

### 5. Context Passing

| Sub-validator | Context received |
|---------------|-----------------|
| `ProjectValidator` | `{}` |
| `ProjectRunValidator` | `{'project': validated_data['project']}` |
| `ModelValidator` | `{'project': validated_data['project'], 'project_run': <current_run>}` |
| `ModelRunValidator` | `{}` (model context implicit via dispatch) |
| `DatasetValidator` | `{}` (model_run context passed by `DefaultValidator`) |
| `TaskValidator` | `{}` (dataset context passed by `DefaultValidator`) |
| `TeamValidator` | `{}` |
| `CatalogModelValidator` | `{}` (no context — catalog entries are standalone) |
| `CatalogDatasetValidator` | `{}` (no context — catalog entries are standalone) |

---

### 6. Extensibility

- **New kind:** add a new `<Kind>Validator.py`, export from `__init__.py`, add a `kind=='<kind>'` branch in `DefaultValidator.validate()` and a `_validate_<kind>()` method. Current dispatch: `project`, `project_run`, `model`, `model_run`, `dataset`, `task`, `catalog_model`, `catalog_dataset`.
- **Catalog kinds** (`catalog_model`, `catalog_dataset`) require no context — `DefaultValidator._validate_catalog_model_kind()` and `_validate_catalog_dataset_kind()` iterate the flat array and validate each item independently. The config data key is `catalog_models` / `catalog_datasets` respectively. Validated instances are stored in `validated_data['catalog_models']` / `validated_data['catalog_datasets']`.
- **New intra-kind rule:** add a `_validate_*` method to the relevant sub-validator
- **New cross-kind rule:** add a `_validate_*` method to `DefaultValidator` and one
  line in `validate()`
- **Update operations:** `operation_mode == 'update'` is the hook; cross-kind update
  rules will be added to `DefaultValidator` in a future ADR

---

## Consequences

- `ConfigSubmitAPI`, `ConfigValidateAPI`, and `ConfigRecordCreateView` access results via
  `validator.validated_data` and `validator.operation_mode` — the old `validator.project`,
  `validator.is_append_mode`, and `validator.project_id` attributes no longer exist
- `ConfigRecordCreateView` submit path creates one `Entity` + `EntityVersion` per kind
  present in `validated_data` (`project`, `project_run`, `model`, `team`)
- `IfactValidator` is unaffected — it does not extend `BaseValidator`
- `BaseValidator.VALIDATE_PREFIX = '_validate_'` replaces the old `CHECK_PREFIX`; all
  contrib family sub-validators should follow the same `_validate_*` convention
