# Spec: Dataset Config Intake

**Date:** 2026-06-18
**ADR:** 0005 — `docs/ADRs/0005-config-intake.md`

---

## Goal

Enable config submission with `[[datasets]]` data anchored to a `model_run` entity, creating `dataset` entities linked via `EntityRelationship(label='produced')`. Mirrors the existing `model_run` intake pattern exactly.

---

## Entity Hierarchy

```
project
  └── project_run      label='runs'
        └── model       label='requires'
              └── model_run  label='performs'
                    └── dataset  label='produced'  ← this spec
```

---

## Components

### 1. `DatasetValidator`

**File:** `pipes/family/contrib/default/validators/DatasetValidator.py`

Wraps `DatasetSchemaV1` via `BaseValidator`. No custom validation methods needed.

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.dataset import DatasetSchemaV1

class DatasetValidator(BaseValidator):
    SCHEMA_CLASS = DatasetSchemaV1
```

### 2. `DefaultValidator` — `kind='dataset'` dispatch

**File:** `pipes/family/contrib/default/validators/DefaultValidator.py`

- Add `'datasets': []` to `validated_data` in `__init__`
- Add `elif self.kind == 'dataset': return self._validate_dataset_kind()` in `validate()`
- Add `_validate_dataset_kind()`: requires `context['model_run']`, validates `data['datasets']` list via `DatasetValidator`, populates `validated_data['datasets']`

### 3. `ConfigRecordUpdateView` — `dataset` submit path and validator context

**File:** `pipes/config/views/ConfigRecordUpdateView.py`

**Validator context** (both save and submit paths):
```python
elif context_kind == 'dataset' and anchor_entity:
    validator_context['model_run'] = anchor_entity.current_version.metadata
```

**Submit path** — new `elif context_kind == 'dataset' and anchor_entity:` branch:
1. `anchor_model_run = anchor_entity`
2. Create `dataset` entities from `vd['datasets']`
3. Link: `EntityRelationship(source=anchor_model_run, label='produced', target=dataset_entity)`
4. Walk up to project for redirect:
   - `performs` → model entity (via `EntityRelationship(target=anchor_model_run, label='performs').source`)
   - `requires` → project_run entity
   - `runs` → project entity
5. Redirect to `project_model_detail(project_pk, model_pk)` (fallback: `project_list`)

### 4. Model Run Detail Template

**File:** `pipes/family/templates/project-model-run-detail.html`

Add `+ Dataset` dropdown button in the header (same blue style as other `+` buttons):

```html
<div class="dropdown">
  <button class="btn btn-sm dropdown-toggle" style="background-color:#0079C2;color:#fff;"
          data-bs-toggle="dropdown">
    <i class="fa-solid fa-plus me-1"></i>{{ kind_labels_singular.dataset|default:"Dataset" }}
  </button>
  <ul ...>
    <li><h6 ...>Add {{ kind_labels_singular.dataset|default:"Dataset" }}</h6></li>
    <li><hr ...></li>
    <li><a href="{% url 'myproject_config_record_create' %}?anchor={{ run_entity.pk }}&kind=dataset">From Config</a></li>
    <li><a href="{% url 'diagram_record_create' %}">From Diagram</a></li>
  </ul>
</div>
```

---

## Data Shape

Config file contains only `[[datasets]]` — no other sections:

```toml
[[datasets]]
name = "wecc_demand_2025_baseline"
description = "Hourly demand profiles for WECC."
version = "1.0.0"
data_format = "parquet"
```

---

## Context and URL

- **Entry point:** `?anchor=<model_run_pk>&kind=dataset`
- **Validator context key:** `context['model_run']` = anchor model_run metadata
- **Relationship label:** `produced`
- **Redirect after submit:** `project_model_detail(project_pk, model_pk)`

---

## Files Changed

| File | Action |
|---|---|
| `pipes/family/contrib/default/validators/DatasetValidator.py` | Create |
| `pipes/family/contrib/default/validators/__init__.py` | Export `DatasetValidator` |
| `pipes/family/contrib/default/validators/DefaultValidator.py` | Add `dataset` dispatch |
| `pipes/config/views/ConfigRecordUpdateView.py` | Add `dataset` validator context + submit path |
| `pipes/family/templates/project-model-run-detail.html` | Add `+ Dataset` dropdown |

---

## Out of Scope

- Dataset listing / detail views (deferred)
- `task` intake kind (deferred)
