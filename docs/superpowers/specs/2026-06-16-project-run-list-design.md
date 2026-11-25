# ProjectRunListView Design

**Date:** 2026-06-16
**Status:** Approved

---

## Overview

Extract the project runs table from `ProjectOverviewView` into a dedicated `ProjectRunListView`, following the same pattern as `ProjectTeamListView` and `ProjectModelListView`. The project overview card becomes a lightweight count summary with a "View all" link. The left sidebar gains a "Project Runs" nav link in the Project section.

---

## View

**File:** `pipes/family/views/project/ProjectRunListView.py`

- `LoginRequiredMixin, View`
- RBAC: `user_has_role_on_object(request.user, entity, min_level=1)`
- Query (moved from `ProjectOverviewView`):
  ```python
  run_entities = Entity.objects.filter(
      incoming_relationships__source=entity,
      incoming_relationships__label='runs',
  ).prefetch_related(
      Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
  ).order_by('name')

  model_count_map = {
      row['source_id']: row['n']
      for row in EntityRelationship.objects
      .filter(source__in=run_entities, label='requires')
      .values('source_id')
      .annotate(n=Count('id'))
  }

  project_runs = [
      {'entity': run, 'meta': run.current_versions[0].metadata if run.current_versions else {}, 'model_count': model_count_map.get(run.pk, 0)}
      for run in run_entities
  ]
  ```
- Render: `project/project-run-list.html`
- Context: `entity`, `family`, `kind`, `list_url`, `project_runs`

**`ProjectOverviewView` changes:**
- Remove `run_entities`, `model_count_map`, and `project_runs` query + context
- The overview template Project Runs card becomes a lightweight summary (count + link)

---

## URL

```python
path("project/<int:pk>/runs/", ProjectRunListView.as_view(), name="project_run_list"),
```

Added to `pipes/family/urls.py`.

---

## Template

**File:** `pipes/family/templates/project/project-run-list.html`

- Extends `base.html`, includes `project-left-sidebar.html`
- Breadcrumb: MyProject → Projects → Project(name) → Project Runs
- Table: `table k-table`, `container-fluid px-4 my-4`
- Columns: **Name** (link to `project_run_detail`), **Description**, **Models** (count, centered), **Start**, **End**, **View** (icon button)
- Empty state: "No project runs yet."

---

## Left Sidebar Update

`pipes/family/templates/project/project-left-sidebar.html` — add Project Runs link in the Project section, between Pipeline and Timeline:

```html
<li class="nav-item mb-1">
  <a href="{% url 'project_run_list' entity.pk %}"
     class="nav-link {% if request.resolver_match.url_name == 'project_run_list' or request.resolver_match.url_name == 'project_run_detail' %}active{% endif %}"
     title="Project Runs" data-bs-toggle="tooltip" data-bs-placement="right">
    <i class="fa-solid fa-rotate"></i><span class="nav-label">Project Runs</span>
  </a>
</li>
```

Active on both `project_run_list` and `project_run_detail`.

---

## Overview Card Update

Replace the Project Runs card table in `project-overview.html` with a compact body:

```html
<div class="card-body small">
  <p class="text-muted mb-2">{{ project_runs_count }} run{{ project_runs_count|pluralize }} in this project</p>
  <a href="{% url 'project_run_list' entity.pk %}" class="text-decoration-none" style="color:#0079C2;">
    View all <i class="fa-solid fa-arrow-right ms-1" style="font-size:0.7rem;"></i>
  </a>
</div>
```

`ProjectOverviewView` passes `project_runs_count` (integer) instead of the full `project_runs` list.

---

## Files Changed

| Action | File |
|--------|------|
| New | `pipes/family/views/project/ProjectRunListView.py` |
| New | `pipes/family/templates/project/project-run-list.html` |
| New | `pipes/family/tests/test_project_run_list_view.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/views/project/ProjectOverviewView.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/family/templates/project/project-left-sidebar.html` |

---

## Out of Scope

- Pagination (not present on other list views)
- Sorting/filtering
- Create project run from the list page
