# Task Views Design

**Date:** 2026-06-23
**Status:** Approved

## Summary

Add project-scoped task list, task detail, and task delete views to the PIPES web application. Tasks sit one level below datasets in the entity hierarchy (`dataset → task` via `requires`). The design mirrors the existing dataset list/detail/delete pattern and adds an inline tasks table to the dataset detail page.

---

## URL Structure

Three new URLs added to `pipes/family/urls.py`:

| URL | View | Name |
|-----|------|------|
| `project/<int:pk>/tasks/` | `ProjectTaskListView` | `project_task_list` |
| `project/<int:project_pk>/tasks/<int:task_pk>/` | `ProjectTaskDetailView` | `project_task_detail` |
| `project/<int:project_pk>/tasks/<int:task_pk>/delete/` | `ProjectTaskDeleteView` | `project_task_delete` |

Task detail and delete use a short 2-pk URL (`project_pk` + `task_pk`). The view walks up the ancestry at query time rather than encoding it in the URL. This is consistent with the spirit of the dataset pattern but avoids a 7-pk URL.

---

## New Files

- `pipes/family/views/ProjectTaskListView.py`
- `pipes/family/views/ProjectTaskDetailView.py`
- `pipes/family/views/ProjectTaskDeleteView.py`
- `pipes/family/templates/project-task-list.html`
- `pipes/family/templates/project-task-detail.html`

---

## Modified Files

- `pipes/family/views/__init__.py` — add 3 imports
- `pipes/family/urls.py` — add 3 URL patterns + 3 view imports
- `pipes/family/templates/project-left-sidebar.html` — wire Tasks link, extend active condition
- `pipes/family/templates/project-dataset-detail.html` — add inline tasks table section

---

## Views

### ProjectTaskListView

- Access: `min_level=1` (Viewer+)
- Queries `downstream(project).filter(kind='task')` using the existing PostgreSQL recursive CTE utility.
- Bulk-walks ancestry for all tasks in 4 queries:
  1. `requires` (task → dataset)
  2. `produced` (dataset → model_run) — note: label on the *incoming* side of dataset is `produced` from model_run
  3. `performs` (model_run → model)
  4. `requires` (model → project_run)
- Builds a list of dicts: `{entity, name, label, status, dataset, model_run, model, project_run}`.
- Sorts by `name`.
- Renders `project-task-list.html`.

### ProjectTaskDetailView

- Access: `min_level=1` (Viewer+)
- Accepts `project_pk` + `task_pk`.
- Fetches task entity; verifies it is downstream of project via `downstream(project).filter(pk=task_pk)` — raises 404 if not found (acts as IDOR guard).
- Walks up ancestry from task to build context: dataset, model_run, model, project_run.
- Passes full `task_meta` (all fields from `Task` schema) to template.
- Passes `can_delete` = `user_has_role_on_object(project, min_level=3)` (Editor+) — used to gate the delete action in the template. Named `can_delete` (not `is_admin`) to reflect that it's Editor-level, not Admin-level.
- Ancestry walk direction: task is the *target* of a `requires` relationship where the dataset is the source. So: `EntityRelationship.objects.filter(target=task_entity, label='requires').select_related('source')` → source is the dataset. Then walk up from dataset as in the existing dataset detail view.
- Renders `project-task-detail.html`.

### ProjectTaskDeleteView

- Access: `min_level=3` (Editor+) — more permissive than dataset delete (which requires Admin/4).
- POST only.
- Fetches project and task; verifies task is downstream of project.
- Tasks have no downstream children (leaf nodes), so no `downstream()` walk needed — deletes task entity + its own relationships only.
- On success: `messages.success(...)`, redirects to `project_task_list`.

---

## Templates

### project-task-list.html

Follows `project-dataset-list.html` exactly.

- Breadcrumb: MyProject → Projects → Project[pk] → Tasks
- Table columns: Kind / Name / Label / Status / Dataset / Model Run / Model / Project Run / Created
- Status displayed as a colored badge:
  - `SUCCESS` → green
  - `RUNNING` → blue (`#0079C2`)
  - `PENDING` → yellow (`#FFC423`)
  - `FAILURE` → red (danger)
- Name links to `project_task_detail`.
- Dataset / Model Run / Model / Project Run cells link to their respective detail pages where ancestry is available.
- Empty state: "No tasks yet."

### project-task-detail.html

Follows `project-dataset-detail.html`.

- Breadcrumb: MyProject → Projects → Project[pk] → Tasks → Task[pk]
- Header: task name (h4) + description (muted small). Actions dropdown (Editor+) with Delete modal (same pattern as dataset detail). No "+ Tasks" dropdown (tasks are leaf nodes).
- **Full schema table** (all fields rendered, omitting blank/null ones):
  - Name, Label, Status (badge), Description
  - Assignee (first name, last name, email, organization)
  - Scheduled Start, Scheduled End, Completion Date
  - Source Code (location link, branch, tag)
  - Input Datasets (comma-joined list)
  - Output Datasets (comma-joined list)
  - Input Parameters (key/value pairs)
  - Output Values (key/value pairs)
  - Logs, Notes
  - Steps (inline numbered list: step name + description)
- **Context table** below schema: Dataset → Model Run → Model → Project Run, each with link to their detail page.
- Delete modal confirms on task name, posts to `project_task_delete`. Delete action shown only when `can_delete` is true (Editor+).

### project-dataset-detail.html (modified)

Adds a new section at the bottom of the page, after the existing Context table:

```
── Tasks ──────────────────────────────────────────
  Name | Label | Status | Created
  [task rows linking to project_task_detail]
  (or "No tasks yet." if empty)
```

- Tasks fetched by `dataset.outgoing_relationships.filter(label='requires').values_list('target_id')` → `Entity.objects.filter(pk__in=..., kind='task')`.
- Section heading uses `fa-list-ul` icon (matching sidebar).
- Status badge consistent with task list and task detail.

### project-left-sidebar.html (modified)

- Tasks `<a>` href changed from `"#"` to `{% url 'project_task_list' entity.pk %}`.
- Active condition extended: `request.resolver_match.url_name == 'project_task_list' or request.resolver_match.url_name == 'project_task_detail'`.

---

## Access Control Summary

| Action | Minimum Role |
|--------|-------------|
| View task list | Viewer (1) |
| View task detail | Viewer (1) |
| Delete task | Editor (3) |

---

## Out of Scope

- Task edit / update views (no config update flow for tasks in this design)
- Inline task status toggle
- Task filtering or sorting controls on the list page
- Pagination (follows existing list pages which have none)
