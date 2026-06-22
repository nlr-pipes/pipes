# Spec: Model Run Config Intake

**Date:** 2026-06-18
**ADR:** 0005 — `docs/ADRs/0005-config-intake.md`

---

## Goal

Enable users to submit a config with `[[model_runs]]` data anchored to a specific model entity,
creating `model_run` entities linked via `EntityRelationship(label='has_run')`. Mirrors the
existing `project_run` intake pattern.

---

## Components

### 1. `ModelRunValidator`

**File:** `pipes/family/contrib/default/validators/ModelRunValidator.py`

Wraps `ModelRunSchemaV1`. Accepts a single `model_run` dict, validates via Pydantic, stores
instance. Follows the same `BaseValidator` pattern as `ProjectRunValidator`.

### 2. `DefaultValidator` — `kind='model_run'` dispatch

**File:** `pipes/family/contrib/default/validators/DefaultValidator.py`

New `_validate_model_run_kind()` method:
- Requires `context['model']` (anchor model metadata dict) — returns error if absent
- Validates `data['model_runs']` list via `ModelRunValidator` (one per entry)
- Populates `validated_data['model_runs']` list
- No date containment validation (ModelRunSchemaV1 has no scheduled dates)

`validate()` gains `elif self.kind == 'model_run': return self._validate_model_run_kind()`

### 3. `ConfigRecordUpdateView` — `model_run` submit path

**File:** `pipes/config/views/ConfigRecordUpdateView.py`

New `elif intake_kind == 'model_run' and anchor_entity:` branch after the `project_run` branch:

1. `anchor_model = anchor_entity` (the model entity)
2. Create `model_run` entities from `vd['model_runs']`, each linked:
   `EntityRelationship(source=anchor_model, label='has_run', target=model_run_entity)`
3. Add all created entities to `ConfigRecord.entities` M2M
4. Set `ConfigRecord.status = SUBMITTED`
5. Redirect: walk up `EntityRelationship(target=anchor_model, label='requires')` to get
   `project_run_entity`, then `EntityRelationship(target=project_run_entity, label='runs')`
   to get `project_entity`. Redirect to `project_model_detail(project_entity.pk, anchor_model.pk)`.
   Fall back to `project_overview(project_entity.pk)` if traversal fails.

---

## Data Shape

Config file contains only `[[model_runs]]` — no `[project]`, `[project_run]`, or `[model]` sections:

```toml
[[model_runs]]
name = "dsgrid_baseline_2025"
description = "dsgrid demand run for 2025 baseline."
version = "3.0.0"
```

---

## Entity Hierarchy

```
model  (anchor)
  └── model_run   label='has_run'   ← created by this intake
```

---

## Relationship Label

`has_run` — consistent with `runs` (project→project_run) and `requires` (project_run→model).

---

## Files Changed

| File | Action |
|---|---|
| `pipes/family/contrib/default/validators/ModelRunValidator.py` | Create |
| `pipes/family/contrib/default/validators/__init__.py` | Export `ModelRunValidator` |
| `pipes/family/contrib/default/validators/DefaultValidator.py` | Add `model_run` dispatch |
| `pipes/config/views/ConfigRecordUpdateView.py` | Add `model_run` submit path |

---

## Out of Scope

- Date containment validation (ModelRunSchemaV1 has no scheduled dates)
- `dataset` and `task` intake kinds (deferred)
- Model run listing / detail views (deferred)
