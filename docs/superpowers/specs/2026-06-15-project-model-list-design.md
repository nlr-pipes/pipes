# ProjectModelListView + ProjectModelDetailView Design

**Date:** 2026-06-15
**Status:** Approved

---

## Overview

Add a model listing page and a model detail page to the project sub-navigation, following the established `ProjectTeamListView` / `ProjectTeamDetailView` pattern exactly.

The left sidebar "Models" nav link (currently pointing to `#`) is wired to the new list view.

---

## URLs

Two new entries in `pipes/family/urls.py`:

```python
path("project/<int:pk>/models/",
     ProjectModelListView.as_view(), name="project_model_list"),
path("project/<int:project_pk>/models/<int:model_pk>/",
     ProjectModelDetailView.as_view(), name="project_model_detail"),
```

---

## Views

### ProjectModelListView

File: `pipes/family/views/project/ProjectModelListView.py`

- `LoginRequiredMixin`, `View`
- RBAC: `user_has_role_on_object(request.user, entity, min_level=1)` on the project entity
- Query: `downstream(entity).filter(kind='model')` with `Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')`
- Build list of dicts: `{entity, name, type, description, scheduled_start, scheduled_end}` extracted from `current_versions[0].metadata`
- Sort by `name`
- Render: `project/project-model-list.html`
- Context: `entity`, `family`, `kind`, `list_url`, `models`

### ProjectModelDetailView

File: `pipes/family/views/project/ProjectModelDetailView.py`

- `LoginRequiredMixin`, `View`
- RBAC: `user_has_role_on_object(request.user, project, min_level=1)` on project
- Fetch project: `get_object_or_404(Entity, pk=kwargs['project_pk'])`
- Fetch model: `get_object_or_404(downstream(project).filter(kind='model'), pk=kwargs['model_pk'])`
- Extract metadata from `model.current_version.metadata`
- Affiliated team (reverse `affiliated` relationship):
  ```python
  Entity.objects.filter(
      outgoing_relationships__target=model,
      outgoing_relationships__label='affiliated',
      kind='team',
  ).first()
  ```
- Render: `project/project-model-detail.html`
- Context: `entity` (project), `family`, `kind`, `list_url`, `model_entity`, `model_meta`, `affiliated_team`

---

## Templates

### project-model-list.html

- Extends `base.html`, includes `project/project-left-sidebar.html`
- Breadcrumb: MyProject → Projects → Project(name) → Models
- Table columns: **Name** (link to `project_model_detail`), **Type**, **Description**, **Schedule** (`scheduled_start` – `scheduled_end`)
- Empty state: "No models yet."
- Follows `project-team-list.html` structure: `container-fluid px-4 my-4`, `table k-table`

### project-model-detail.html

- Extends `base.html`, includes `project/project-left-sidebar.html`
- Breadcrumb: MyProject → Projects → Project(name) → Models → Model(name)
- Section 1 — **Model Details**: key/value display of all `ModelSchemaV1` fields: name, display_name, type, description, scheduled_start, scheduled_end, modeling_team, assumptions, expected_scenarios, scenario_mappings
- Section 2 — **Affiliated Team**: link to `project_team_detail` if a team exists, otherwise "—"
- Follows `project-team-detail.html` visual style

---

## Left Sidebar Update

`pipes/family/templates/project/project-left-sidebar.html` — replace the `href="#"` on the Models nav link with:

```html
<a href="{% url 'project_model_list' entity.pk %}" ...>
```

---

## Files Changed

| Action | File |
|--------|------|
| New | `pipes/family/views/project/ProjectModelListView.py` |
| New | `pipes/family/views/project/ProjectModelDetailView.py` |
| New | `pipes/family/templates/project/project-model-list.html` |
| New | `pipes/family/templates/project/project-model-detail.html` |
| Modified | `pipes/family/views/project/__init__.py` |
| Modified | `pipes/family/urls.py` |
| Modified | `pipes/family/templates/project/project-left-sidebar.html` |

---

## Out of Scope

- Model edit / create from the web UI
- Model runs list (deferred — sidebar link stays `#`)
- Pagination (not present on team list either)
