# Spec: Model Run List, Detail, and Delete Views

**Date:** 2026-06-18
**ADR:** 0007 — `docs/ADRs/0007-default-family.md`

---

## Goal

Add `ProjectModelRunListView`, `ProjectModelRunDetailView`, and `ProjectModelRunDeleteView` to surface model_run entities created via config intake. Mirrors the existing Model List / Model Detail / Model Delete pattern exactly.

---

## URL Structure

```
GET  /project/<project_pk>/models/<model_pk>/runs/
     → ProjectModelRunListView    name: project_model_run_list

GET  /project/<project_pk>/models/<model_pk>/runs/<run_pk>/
     → ProjectModelRunDetailView  name: project_model_run_detail

POST /project/<project_pk>/models/<model_pk>/runs/<run_pk>/delete/
     → ProjectModelRunDeleteView  name: project_model_run_delete
```

---

## Views

### ProjectModelRunListView

**File:** `pipes/family/views/ProjectModelRunListView.py`

- Fetches `project = Entity(pk=project_pk)`, `model = Entity(pk=model_pk)`
- Validates `model` is in `downstream(project).filter(kind='model')` — 404 if not
- RBAC: `user_has_role_on_object(user, project, min_level=1)` — raises `PermissionDenied` if fails
- Fetches model runs: `downstream(model).filter(kind='model_run')` with `is_current=True` versions prefetched
- Passes `model_runs` list (name, version, description, notes from metadata) to template

**Template context:**
```python
{
    'entity': project,
    'model_entity': model,
    'model_runs': [...],  # list of dicts with entity, name, version, description
    'list_url': reverse('project_list'),
    'family': project.family,
    'kind': project.kind,
}
```

---

### ProjectModelRunDetailView

**File:** `pipes/family/views/ProjectModelRunDetailView.py`

- Fetches `project`, `model`, `model_run` — scoped via `downstream(model).filter(kind='model_run')`
- RBAC: Viewer on project
- Passes all `ModelRunSchemaV1` metadata fields to template

**Template context:**
```python
{
    'entity': project,
    'model_entity': model,
    'run_entity': model_run,
    'run_meta': model_run.current_version.metadata,
    'list_url': reverse('project_list'),
    'family': project.family,
    'kind': project.kind,
}
```

---

### ProjectModelRunDeleteView

**File:** `pipes/family/views/ProjectModelRunDeleteView.py`

- POST only. Fetches `project`, `model`, `model_run`
- RBAC: Admin (min_level=4) on project — raises `PermissionDenied` if fails
- `downstream(model_run)` collects all descendants
- `transaction.atomic()`: delete all `EntityRelationship` rows, then all entity PKs
- Redirects to `project_model_run_list(project_pk, model_pk)`
- Success message: `"{name}" deleted.`

---

## Templates

### `project-model-run-list.html`

Breadcrumb:
```
MyProject › [Projects] › [Project][pk] › [Models] › [Model][pk] › [Model Runs]
```
Uses `kind_labels` / `kind_labels_singular` throughout.

Table: Name (link to detail), Version, Description, Created. Empty state: "No model runs yet."

Header: `<h4>` with kind label, subtitle with parent model name. No action buttons in header (runs are created via configs).

---

### `project-model-run-detail.html`

Breadcrumb:
```
MyProject › [Projects] › [Project][pk] › [Models] › [Model][pk] › [Model Runs] › [Model Run][pk]
```

Shows `ModelRunSchemaV1` fields in a `k-table`:
- Name, Version, Description, Notes
- Assumptions (bulleted list if non-empty)
- Source Code: repo, branch, commit (if present)
- Config: key-value pairs (if non-empty)
- Env Deps: key-value pairs (if non-empty)

Header: Actions dropdown with "Delete [Model Run]" (opens delete modal).

Delete modal: confirms deletion of `run_meta.name`, POSTs to `project_model_run_delete`.

---

## Left Sidebar

`project-left-sidebar.html` Model Runs item stays disabled (`href="#"`). Model run list is accessed from the model detail page (breadcrumb navigation only). No sidebar changes needed.

---

## Model Detail Page — Link to Run List

Add a "Model Runs" section or link on `project-model-detail.html` so users can navigate from model → run list. A simple link below the model info table:

```html
<a href="{% url 'project_model_run_list' entity.pk model_entity.pk %}">
  View {{ kind_labels.model_run|default:"Model Runs" }} →
</a>
```

---

## Files Changed

| File | Action |
|---|---|
| `pipes/family/views/ProjectModelRunListView.py` | Create |
| `pipes/family/views/ProjectModelRunDetailView.py` | Create |
| `pipes/family/views/ProjectModelRunDeleteView.py` | Create |
| `pipes/family/views/__init__.py` | Export all three |
| `pipes/family/urls.py` | Register three URL patterns |
| `pipes/family/templates/project-model-run-list.html` | Create |
| `pipes/family/templates/project-model-run-detail.html` | Create |
| `pipes/family/templates/project-model-detail.html` | Add link to run list |

---

## Out of Scope

- Wiring Model Runs into the left sidebar (requires model context not available in static sidebar)
- Model run edit/update functionality
- Pagination on run list
