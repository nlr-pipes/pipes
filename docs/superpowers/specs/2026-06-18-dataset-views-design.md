# Spec: Dataset List, Detail, and Delete Views

**Date:** 2026-06-18
**ADR:** 0007 — `docs/ADRs/0007-default-family.md`

---

## Goal

Add `ProjectDatasetListView`, `ProjectDatasetDetailView`, and `ProjectDatasetDeleteView`. Dataset list is at project scope (all datasets anywhere in the project subgraph). Detail and delete use full ancestry URL. Wire the left sidebar Datasets item. Mirrors the model run views pattern.

---

## URL Structure

```
GET  /project/<pk>/datasets/
     → ProjectDatasetListView    name: project_dataset_list

GET  /project/<project_pk>/runs/<run_pk>/models/<model_pk>/model-runs/<model_run_pk>/datasets/<ds_pk>/
     → ProjectDatasetDetailView  name: project_dataset_detail

POST /project/<project_pk>/runs/<run_pk>/models/<model_pk>/model-runs/<model_run_pk>/datasets/<ds_pk>/delete/
     → ProjectDatasetDeleteView  name: project_dataset_delete
```

---

## Views

### ProjectDatasetListView

**File:** `pipes/family/views/ProjectDatasetListView.py`

- Fetches `project = Entity(pk=pk)`
- RBAC: Viewer (min_level=1) on project
- Fetches all datasets: `downstream(project).filter(kind='dataset')` with `is_current=True` versions prefetched
- For each dataset, walks upstream to resolve ancestry:
  - `produced` label → model_run source
  - `performs` label → model source
  - `requires` label → project_run source
- Passes `datasets` list to template — each item: `{entity, name, version, data_format, model_run, model, project_run}`

**Template context:**
```python
{
    'entity': project,
    'datasets': [...],
    'list_url': reverse('project_list'),
    'family': project.family,
    'kind': project.kind,
}
```

---

### ProjectDatasetDetailView

**File:** `pipes/family/views/ProjectDatasetDetailView.py`

- Loads entities from URL kwargs: `project_pk`, `run_pk`, `model_pk`, `model_run_pk`, `ds_pk`
- Each scoped via its relationship to parent (no `downstream()` needed — direct PK lookup with kind filter is sufficient)
- RBAC: Viewer (min_level=1) on project
- Passes all `DatasetSchemaV1` metadata fields as `ds_meta`

**Template context:**
```python
{
    'entity': project,
    'run_entity': project_run,
    'model_entity': model,
    'model_run_entity': model_run,
    'ds_entity': dataset,
    'ds_meta': dataset.current_version.metadata,
    'list_url': reverse('project_list'),
    'family': project.family,
    'kind': project.kind,
}
```

---

### ProjectDatasetDeleteView

**File:** `pipes/family/views/ProjectDatasetDeleteView.py`

- POST only. Loads project + dataset from URL kwargs.
- RBAC: Admin (min_level=4) on project
- `downstream(dataset)` collects descendants (tasks etc.)
- `transaction.atomic()`: delete all `EntityRelationship` rows, then entity PKs
- Redirects to `project_dataset_list(project_pk)`
- Success message: `"{name}" deleted.`

---

## Templates

### `project-dataset-list.html`

Breadcrumb:
```
MyProject › [Projects] › [Project][pk] › [Datasets]
```

Table columns: Kind, Name, Version, Format, [Project Run], [Model], [Model Run], Created.

Each Name links to `project_dataset_detail` (requires all ancestry PKs from the dataset's upstream walk).

Header: `<h4>` with `kind_labels.dataset`, subtitle with project name.

Empty state: "No [datasets] yet."

---

### `project-dataset-detail.html`

Breadcrumb:
```
MyProject › [Projects] › [Project][pk] › [Project Runs] › [Project Run][pk] › [Models] › [Model][pk] › [Model Runs] › [Model Run][pk] › [Datasets] › [Dataset][pk]
```

All breadcrumb labels use `kind_labels` / `kind_labels_singular`.

Shows all `DatasetSchemaV1` fields in a `k-table`:
- Name, Display Name, Version, Data Format, Description
- Registration Author (name + email)
- Source Code (location, branch, tag)
- Location (system + path)
- Temporal Info (extent, resolution)
- Spatial Info (extent, resolution)
- Scenarios, Sensitivities, Weather Years, Model Years, Units

Header: Actions dropdown with "Delete [Dataset]" (opens delete modal).

---

## Left Sidebar

In `project-left-sidebar.html`, wire the Datasets item:

```html
<a href="{% url 'project_dataset_list' entity.pk %}" 
   class="nav-link {% if request.resolver_match.url_name == 'project_dataset_list' or request.resolver_match.url_name == 'project_dataset_detail' %}active{% endif %}">
  <i class="fa-solid fa-table-list"></i><span class="nav-label">{{ kind_labels.dataset|default:"Datasets" }}</span>
</a>
```

---

## Files Changed

| File | Action |
|---|---|
| `pipes/family/views/ProjectDatasetListView.py` | Create |
| `pipes/family/views/ProjectDatasetDetailView.py` | Create |
| `pipes/family/views/ProjectDatasetDeleteView.py` | Create |
| `pipes/family/views/__init__.py` | Export all three |
| `pipes/family/urls.py` | Register three URL patterns |
| `pipes/family/templates/project-dataset-list.html` | Create |
| `pipes/family/templates/project-dataset-detail.html` | Create |
| `pipes/family/templates/project-left-sidebar.html` | Wire Datasets link |

---

## Out of Scope

- Dataset edit/update
- Task intake kind (deferred)
- Pagination on dataset list
