# Spec: Context-Aware Config Intake

**Date:** 2026-06-18
**ADR:** 0005 — `docs/ADRs/0005-config-intake.md`

---

## Goal

When a user clicks "+ From Config" on a project sub-page (e.g. the Project Run listing), the config create page knows the parent entity context and the target kind. The validator dispatches on `kind` to validate only the relevant sections. The config page shows a context banner so the user knows what they are adding.

---

## Entity Hierarchy

Config intake supports the full entity hierarchy via a consistent `anchor` + `kind` pattern:

```
project                     ← kind='project', anchor=None
  └── project_run           ← kind='project_run', anchor=project entity
        └── model           ← kind='model', anchor=project_run entity
              └── model_run ← kind='model_run', anchor=model entity
                    └── dataset  ← kind='dataset', anchor=model_run entity
                          └── task  ← kind='task', anchor=dataset entity
```

Each level's `anchor` is the immediate parent entity.

---

## Section 1: URL Structure and Context Passing

Context is passed via GET query params to `ConfigRecordCreateView`:

```
GET /myproject/configs/create/?anchor=<entity_pk>&kind=<kind>
```

Examples:
```
/myproject/configs/create/?anchor=42&kind=project_run   ← from run listing page
/myproject/configs/create/                              ← generic project create (no context)
```

**On GET**, `ConfigRecordCreateView`:
1. Reads `anchor` and `kind` from `request.GET`
2. Validates: confirms `anchor` entity exists and requesting user has at least Viewer access; confirms `kind` is a valid `FamilyKind` for the active family
3. If either is invalid or absent, falls back to generic (no-context) mode — no error raised
4. Passes `anchor_entity`, `kind`, and context display data to the template

**On POST (create)**, stores context on the new `ConfigRecord`:
- `ConfigRecord.anchor = Entity(pk=anchor_pk)`
- `ConfigRecord.view = kind` (reuses the existing `view` field)

Then redirects to `ConfigRecordUpdateView` as today.

---

## Section 2: Context Banner

When `anchor` and `kind` are present and valid, both the **create page** and the **update page** show a context banner above the form:

```
📎 Adding [Project Runs] to: Solar Integration Study  (Project)
```

- Label uses `kind_labels.project_run` for the plural kind label (e.g. "Project Runs", "Scenarios" for ifac)
- Parent name from `anchor.current_version.metadata.name`
- Parent kind label from `kind_labels_singular` for the anchor's kind
- Banner is read from `record.anchor` and `record.view` on the update page — context is durable

---

## Section 3: Validator Dispatch on `kind`

`DefaultValidator.__init__` gains an optional `context` dict parameter. The view populates it from `record.anchor`:

```python
parent_metadata = record.anchor.current_version.metadata if record.anchor else None
validator = ValidatorClass(data, kind=record.view or 'project', context={'parent': parent_metadata})
```

`DefaultValidator.validate()` dispatches on `kind`:

| `kind` | Config must contain | Parent context | Status |
|---|---|---|---|
| `'project'` | `[project]` + optional runs/teams | None | Implemented |
| `'project_run'` | `[[project_runs]]` (no `[project]` section) | Project metadata | **This spec** |
| `'model'` | Models within runs | Project run metadata | Deferred |
| `'model_run'` | Model run data | Model metadata | Deferred |
| `'dataset'` | Dataset data | Model run metadata | Deferred |
| `'task'` | Task data | Dataset metadata | Deferred |

For `kind='project_run'`:
- Skips `_validate_project()` — no `[project]` section expected
- Runs `_validate_project_runs()` using the existing `ProjectRunValidator`
- Validates date containment against parent project dates from `context['parent']`
- Returns `validated_data = {'project_runs': [...], 'models': [...]}`

The validator pattern is consistent — adding a new kind requires:
1. A new sub-validator class (e.g. `ModelRunValidator`)
2. A dispatch branch in `DefaultValidator.validate()`
3. A `_validate_<kind>()` method

---

## Section 4: Submit — Entity Creation and Relationship Linking

On submit for `kind='project_run'`:

1. Fetch `parent_project = record.anchor`
2. Create `project_run` + `model` entities (same `_create_entity` helper as today)
3. Link each new run to parent: `EntityRelationship(source=parent_project, label='runs', target=run_entity)`
4. Link models to runs: `EntityRelationship(source=run_entity, label='requires', target=model_entity)`
5. Add all created entities to `ConfigRecord.entities` M2M
6. Set `ConfigRecord.status = SUBMITTED`
7. Redirect to `project_overview(parent_project.pk)`

The general pattern for all future kinds:
- Create entities for the submitted kind
- Link to `record.anchor` with the appropriate relationship label
- Redirect to the parent's detail page

---

## Section 5: Entry Points

**Implemented in this spec:**
- `project-run-list.html` — "+ From Config" button links to:
  ```
  /myproject/configs/create/?anchor={{ entity.pk }}&kind=project_run
  ```

**Future entry points (not in scope, pattern only):**
- Model listing → `?anchor=<run_pk>&kind=model`
- Model Run listing → `?anchor=<model_pk>&kind=model_run`
- Dataset listing → `?anchor=<model_run_pk>&kind=dataset`
- Task listing → `?anchor=<dataset_pk>&kind=task`

**Unchanged:**
- Project listing "+ From Config" → `/myproject/configs/create/` (no params) — project-level create, no context

---

## Files Changed

| File | Action |
|---|---|
| `pipes/config/views/ConfigRecordCreateView.py` | Read `anchor`/`kind` params, validate, pass to template, store on record |
| `pipes/config/views/ConfigRecordUpdateView.py` | Pass `anchor`/`kind` context to validator; context-aware submit path for `project_run` |
| `pipes/config/templates/config-record-create.html` | Add context banner |
| `pipes/config/templates/config-record-update.html` | Add context banner |
| `pipes/family/contrib/default/validators/DefaultValidator.py` | Add `context` param; dispatch on `kind='project_run'` |
| `pipes/family/templates/project-run-list.html` | Update "+ From Config" button URL with `anchor` and `kind` params |

---

## Out of Scope

- `kind='model'`, `'model_run'`, `'dataset'`, `'task'` validator paths (deferred)
- Corresponding entry point buttons on model/dataset/task listing pages (deferred)
- Update mode (modifying existing entities via config re-submission) — deferred per ADR 0005
