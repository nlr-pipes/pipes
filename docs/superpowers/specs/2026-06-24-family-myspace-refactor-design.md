---
title: Refactor — Project views, APIs, templates, and tests from family to myspace
date: 2026-06-24
status: approved
---

## Overview

Project-management views, APIs, templates, tests, and related CSS currently live in `pipes/family`. This refactor relocates them to `pipes/myspace`, which is the correct home for project-facing UI. `pipes/family` retains only family/validator infrastructure, `SetFamilyView`, and the `set-family/` URL.

---

## Scope

### What moves to `pipes/myspace`

**Views** — all 25 `Project*` view files:
`ProjectAccessGroupListView`, `ProjectAccessRoleListView`, `ProjectDatasetDeleteView`, `ProjectDatasetDetailView`, `ProjectDatasetListView`, `ProjectDeleteView`, `ProjectListView`, `ProjectMilestoneListView`, `ProjectModelDeleteView`, `ProjectModelDetailView`, `ProjectModelListView`, `ProjectModelRunDeleteView`, `ProjectModelRunDetailView`, `ProjectOverviewView`, `ProjectPipelineView`, `ProjectRunDeleteView`, `ProjectRunDetailView`, `ProjectRunListView`, `ProjectTaskDeleteView`, `ProjectTaskDetailView`, `ProjectTaskListView`, `ProjectTeamDetailView`, `ProjectTeamListView`, `ProjectTimelineView`

**APIs** — all 5 files:
`PipelineLoadAPI`, `PipelineSaveAPI`, `PipelineMetadataAPI`, `ProjectRunLoadAPI`, `ProjectRunSaveAPI`

**Templates** — all 20 `project-*.html` files from `pipes/family/templates/`

**Tests** — 16 files:
`test_entity_access_group_views.py`, `test_entity_pipeline_timeline_views.py`, `test_pipeline_api.py`, `test_project_dataset_views.py`, `test_project_delete_view.py`, `test_project_list_view.py`, `test_project_milestone_list_view.py`, `test_project_model_detail_view.py`, `test_project_model_list_view.py`, `test_project_model_run_views.py`, `test_project_overview_view.py`, `test_project_run_list_view.py`, `test_project_run_viewer.py`, `test_project_task_views.py`, `test_project_team_detail_view.py`, `test_project_team_list_view.py`

**URLs** — all project and API URL patterns from `pipes/family/urls.py`

### What stays in `pipes/family`

- `views/SetFamilyView.py`
- `tests/test_set_family_view.py`, `test_base_validator.py`, `test_default_validator.py`, `test_context_processor.py`, `test_sync_families.py`
- `contrib/` (schemas, validators), `common/`, `models.py`, `context_processors.py`, `utils.py`, `management/`, `migrations/`
- `urls.py` retaining only the `set-family/` route

---

## CSS Changes

`pipes/family/static/css/family.css` contains two rules:

```css
.proj-info-table td { ... }
.proj-info-table td.section-header { ... }
```

These rules are needed by:
1. Project templates (moving to `myspace`) — rules added to `pipes/myspace/static/css/myspace.css`
2. Catalog templates (`catalog-dataset-detail.html`, `catalog-model-detail.html`) — rules added to `pipes/catalog/static/css/catalog.css`

`family.css` is then deleted. All `{% static 'css/family.css' %}` references in the moved project templates are updated to `{% static 'css/myspace.css' %}`.

---

## URL Changes

`pipes/myspace/urls.py` gains the 30 project + API URL patterns previously in `pipes/family/urls.py`:

- `api/pipeline/<int:project_pk>/` → `PipelineLoadAPI`
- `api/pipeline/<int:project_pk>/save/` → `PipelineSaveAPI`
- `api/pipeline/metadata/<int:entity_pk>/` → `PipelineMetadataAPI`
- `api/projectrun/<int:run_pk>/` → `ProjectRunLoadAPI`
- `api/projectrun/<int:run_pk>/save/` → `ProjectRunSaveAPI`
- All `project/<pk>/...` and `myspace/projects/` routes

`pipes/family/urls.py` retains only:
```python
path("set-family/", SetFamilyView.as_view(), name="set_family"),
```

`pipes/urls.py` is unchanged — both `pipes.myspace.urls` and `pipes.family.urls` are already included.

---

## Import Updates

All moved files that reference `pipes.family.views` or `pipes.family.apis` are updated to `pipes.myspace.views` and `pipes.myspace.apis` respectively. This includes:
- View files that import sibling views
- Test files that import views under test
- `pipes/myspace/urls.py` imports

A new `pipes/myspace/apis/__init__.py` is created (empty, as `pipes/family/apis/__init__.py` was empty).

---

## `__init__.py` Updates

**`pipes/myspace/views/__init__.py`** — gains all 25 `Project*` imports (retains `MyspaceView`).

**`pipes/family/views/__init__.py`** — retains only `SetFamilyView`.

---

## Documentation Updates

**CLAUDE.md** — project structure tree, key domain apps descriptions for `family` and `myspace` updated to reflect final locations.

**ADR 0006** (`docs/ADRs/0006-family-contrib.md`) — updated to reflect that project views live in `pipes/myspace`.

**ADR 0007** (`docs/ADRs/0007-default-family.md`) — updated to reflect that all project views, APIs, and templates live in `pipes/myspace`.

**ADR 0009** (`docs/ADRs/0009-pipeline-viewer.md`) — updated to reflect pipeline APIs live in `pipes/myspace/apis/`.

**ADR 0010** (`docs/ADRs/0010-project-run-viewer.md`) — updated to reflect `ProjectRunLoadAPI`/`ProjectRunSaveAPI` live in `pipes/myspace/apis/`.

**ADR 0011** (`docs/ADRs/0011-family-context.md`) — updated to reflect project views live in `pipes/myspace`.
