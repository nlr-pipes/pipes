# ADR 0006 — Family and Contrib Validators

**Date:** 2026-05-19
**Updated:** 2026-06-09, 2026-06-11, 2026-06-18, 2026-06-23 (×2), 2026-06-24, 2026-07-07, 2026-10-07 (schema classes renamed to drop the `V1` suffix)
**Status:** Accepted

---

## Context

`config` validates incoming TOML/JSON/YAML config files. The validator must dispatch on
entity kind without a hardcoded `if/elif` chain, and contributors must be able to supply
their own schemas and validation logic via a new directory rather than editing core files.

PIPES also needs to display kind labels (e.g. "Project Run" for `kind="project_run"`) in
the UI without hardcoding them in Python or templates.

---

## Decision

### 1. File Layout

All Pydantic schemas and validator classes live as family subdirectories under
`pipes/family/contrib/`. The `pipes/family` app owns the `Family` and `FamilyKind` DB
models, the `sync_families` management command, and utility functions.

```
pipes/
├── family/
│   ├── models.py               # Family, FamilyKind
│   ├── admin.py
│   ├── migrations/
│   ├── management/
│   │   └── commands/
│   │       └── sync_families.py  # reads registry.json → upserts Family + FamilyKind rows
│   ├── utils.py                  # get_validator_class(family), get_kind_label(family, kind)
│   ├── common/
│   │   ├── schemas.py            # Person, SourceCode (shared base types)
│   │   └── validators.py         # BaseValidator (VALIDATE_PREFIX, context, instance)
│   └── contrib/
│   ├── registry.json             # single registry listing ALL families as a JSON array
│       ├── default/              # PIPES built-in validator family
│       │   ├── schemas/
│       │   │   ├── project.py       # ProjectSchema
│       │   │   ├── project_run.py   # ProjectRunSchema
│       │   │   ├── model.py         # ModelSchema
│       │   │   ├── model_run.py     # ModelRunSchema
│       │   │   ├── dataset.py       # DatasetSchema
│       │   │   └── team.py          # TeamSchema
│       │   └── validators/
│       │       ├── __init__.py          # exports all validators
│       │       ├── DefaultValidator.py  # orchestrator (not a BaseValidator subclass)
│       │       ├── ProjectValidator.py
│       │       ├── ProjectRunValidator.py
│       │       ├── ModelValidator.py
│       │       └── TeamValidator.py
│       └── ifac/                # example contrib family
│           ├── schemas/
│           └── validators/
│               └── IfacValidator.py
```

Import paths:
```python
# Default schemas
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema

# Load validator dynamically
from pipes.family.utils import get_validator_class
ValidatorClass = get_validator_class('default')
```

### 2. `Family` and `FamilyKind` DB Models

```python
# pipes/family/models.py

class Family(models.Model):
    name         = CharField(max_length=100, unique=True)
    display_name = CharField(max_length=200)
    description  = TextField(blank=True)
    validator    = CharField(max_length=500)
    # Python dotted path to the top-level validator class.
    # e.g. "pipes.family.contrib.default.validators.DefaultValidator"
    is_active    = BooleanField(default=True)
    created_at   = DateTimeField(auto_now_add=True)
    updated_at   = DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Family'
        verbose_name_plural = 'Families'
        ordering = ['display_name']


class FamilyKind(models.Model):
    family       = CharField(max_length=100)
    # Matches Family.name — stored as string, not FK, for portability.
    kind         = CharField(max_length=100)
    label        = CharField(max_length=200)
    # Human-readable singular label. e.g. "Project Run"
    label_plural = CharField(max_length=200)
    # Human-readable plural label. e.g. "Project Runs"

    class Meta:
        verbose_name = 'Family Kind'
        verbose_name_plural = 'Family Kinds'
        unique_together = [('family', 'kind')]
        ordering = ['family', 'kind']
```

### 3. `registry.json` Manifest

A single `pipes/family/registry.json` file declares all families as a JSON array.
The `name` value is stable and must not be renamed once deployed.

```json
[
  {
    "name": "default",
    "display_name": "Default",
    "validator": "pipes.family.contrib.default.validators.DefaultValidator",
    "version": "1.0.0",
    "kinds": [
      {"kind": "project",     "label": "Project",     "label_plural": "Projects"},
      {"kind": "project_run", "label": "Project Run", "label_plural": "Project Runs"},
      {"kind": "model",       "label": "Model",       "label_plural": "Models"},
      {"kind": "model_run",   "label": "Model Run",   "label_plural": "Model Runs"},
      {"kind": "dataset",     "label": "Dataset",     "label_plural": "Datasets"},
      {"kind": "task",           "label": "Task",        "label_plural": "Tasks"},
      {"kind": "team",           "label": "Team",        "label_plural": "Teams"},
      {"kind": "catalog_model",  "label": "Model",       "label_plural": "Models"},
      {"kind": "catalog_dataset","label": "Dataset",     "label_plural": "Datasets"}
    ]
  },
  {
    "name": "ifac",
    "display_name": "IFAC",
    "validator": "pipes.family.contrib.ifac.validators.IfacValidator",
    "version": "0.1.0",
    "kinds": [
      {"kind": "project",        "label": "Use Case",  "label_plural": "Use Cases"},
      {"kind": "project_run",    "label": "Scenario",  "label_plural": "Scenarios"},
      {"kind": "model",          "label": "Tool",      "label_plural": "Tools"},
      {"kind": "model_run",      "label": "Tool Run",  "label_plural": "Tool Runs"},
      {"kind": "dataset",        "label": "Dataset",   "label_plural": "Datasets"},
      {"kind": "catalog_model",  "label": "Tool",      "label_plural": "Tools"},
      {"kind": "catalog_dataset","label": "Dataset",   "label_plural": "Datasets"}
    ]
  }
]
```

To add a new family, append a new entry to this array and run `sync_families`.

### 4. `sync_families` Management Command

Reads `pipes/family/registry.json` (the consolidated array) and upserts
`Family` and `FamilyKind` rows.

| Situation | Action |
|---|---|
| `family` not in DB | `CREATE` Family row |
| `family` exists in DB | `UPDATE` display_name, description, validator |
| `kind` not in DB for family | `CREATE` FamilyKind row |
| `kind` exists in DB for family | `UPDATE` label, label_plural |
| `is_active` field | Never touched by sync — admin controls activation |

Run at deploy time: `python manage.py sync_families --settings pipes.settings.local`

The command is idempotent — safe to run multiple times.

### 5. Utility Functions

```python
# pipes/family/utils.py

def get_validator_class(family: str) -> type:
    """Load and return the validator class for the given family name."""
    family_obj = Family.objects.get(name=family)
    module_path, class_name = family_obj.validator.rsplit('.', 1)
    return getattr(importlib.import_module(module_path), class_name)


def get_kind_label(family: str, kind: str, plural: bool = False) -> str:
    """Return the display label for a (family, kind) pair."""
    fk = FamilyKind.objects.filter(family=family, kind=kind).first()
    if not fk:
        return kind
    return fk.label_plural if plural else fk.label
```

### 6. `DefaultValidator` — Orchestrator

`DefaultValidator` is a standalone orchestrator (not a `BaseValidator` subclass). It
accepts `(data, kind)` and validates all kinds present in the config file in hierarchy
order, fail-fast. See ADR 0008 for the complete validator design.

```python
# pipes/family/contrib/default/validators/DefaultValidator.py

class DefaultValidator:
    def __init__(self, data: dict, kind: str):
        self.data = data
        self.kind = kind
        self.errors: list[str] = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: dict = {
            'project':      None,
            'project_runs': [],
            'models':       [],
            'teams':        [],
        }

    def validate(self) -> bool:
        # Validates in order, fail-fast:
        # _validate_project → _validate_project_runs (+ models) → _validate_teams
        # → _validate_run_dates_within_project → _validate_model_dates_within_run
        ...
```

Callers read results from `validator.validated_data` (dict of Pydantic instances) and
`validator.operation_mode` (`'create'` or `'update'`).

### 7. Config Integration

The config views and APIs load the validator dynamically at validate/submit time:

```python
from pipes.family.utils import get_validator_class

ValidatorClass = get_validator_class(family)
validator = ValidatorClass(data, kind='project')
if not validator.validate():
    # handle errors
```

The `kind` passed to the validator is derived from the config context (e.g. URL section,
or the top-level entity kind the user is creating). For the web UI, `kind='project'` is
the only kind currently supported for config intake.

---

## Consequences

- `pipes/family` is the Django app owning `Family`, `FamilyKind`, and the contrib directory.
- `Family.validator` stores the dotted Python path to the top-level validator class.
  `get_validator_class(family)` loads it dynamically — no hardcoded family imports in `config`.
- `FamilyKind` is the source of truth for valid `(family, kind)` pairs and their display labels.
  `get_kind_label(family, kind)` resolves display labels in views and templates.
- `sync_families` runs at deploy time and is idempotent — safe to run multiple times.
- Adding a new validator family requires: appending an entry to `pipes/family/registry.json`, creating a new subdirectory under `pipes/family/contrib/` with schemas and a validator class, and running `sync_families`. No changes to any other app.
- The `kind` vocabulary for the default family: `project`, `project_run`, `model`, `model_run`, `dataset`, `task`, `team`.
- The `kind` vocabulary for the ifac family: `project` (Use Case), `project_run` (Scenario), `model` (Tool), `model_run` (Tool Run), `dataset`.
- `sync_families` reads a single `pipes/family/registry.json` array instead of scanning subdirectories for individual per-family files.
