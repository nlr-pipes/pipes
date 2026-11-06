# Family → MyProject Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move all project-management views, APIs, templates, tests, and CSS from `pipes/family` into `pipes/myproject`, leaving `pipes/family` with only family/validator infrastructure and `SetFamilyView`.

**Architecture:** This is a pure relocation refactor — no logic changes. Files are moved, internal imports updated to reflect new module paths, and `__init__.py` / `urls.py` files are updated accordingly. Django's URL router is unchanged at the root level since both apps are already included.

**Tech Stack:** Django, Python. Run tests with `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local`.

## Global Constraints

- Never use `.venv` or `pyenv` — always run tests via `docker compose exec app python manage.py test`.
- No logic changes to any view, API, or template — only relocate files and update import paths.
- `SetFamilyView` stays in `pipes/family/views/`.
- `pipes/urls.py` is not modified.

---

## File Map

**Created:**
- `pipes/project/apis/__init__.py`
- `pipes/project/apis/PipelineLoadAPI.py`
- `pipes/project/apis/PipelineSaveAPI.py`
- `pipes/project/apis/PipelineMetadataAPI.py`
- `pipes/project/apis/ProjectRunLoadAPI.py`
- `pipes/project/apis/ProjectRunSaveAPI.py`
- `pipes/project/views/ProjectAccessGroupListView.py`
- `pipes/project/views/ProjectAccessRoleListView.py`
- `pipes/project/views/ProjectDatasetDeleteView.py`
- `pipes/project/views/ProjectDatasetDetailView.py`
- `pipes/project/views/ProjectDatasetListView.py`
- `pipes/project/views/ProjectDeleteView.py`
- `pipes/project/views/ProjectListView.py`
- `pipes/project/views/ProjectMilestoneListView.py`
- `pipes/project/views/ProjectModelDeleteView.py`
- `pipes/project/views/ProjectModelDetailView.py`
- `pipes/project/views/ProjectModelListView.py`
- `pipes/project/views/ProjectModelRunDeleteView.py`
- `pipes/project/views/ProjectModelRunDetailView.py`
- `pipes/project/views/ProjectOverviewView.py`
- `pipes/project/views/ProjectPipelineView.py`
- `pipes/project/views/ProjectRunDeleteView.py`
- `pipes/project/views/ProjectRunDetailView.py`
- `pipes/project/views/ProjectRunListView.py`
- `pipes/project/views/ProjectTaskDeleteView.py`
- `pipes/project/views/ProjectTaskDetailView.py`
- `pipes/project/views/ProjectTaskListView.py`
- `pipes/project/views/ProjectTeamDetailView.py`
- `pipes/project/views/ProjectTeamListView.py`
- `pipes/project/views/ProjectTimelineView.py`
- `pipes/project/templates/project-access-groups.html`
- `pipes/project/templates/project-access-roles.html`
- `pipes/project/templates/project-dataset-detail.html`
- `pipes/project/templates/project-dataset-list.html`
- `pipes/project/templates/project-left-sidebar.html`
- `pipes/project/templates/project-list.html`
- `pipes/project/templates/project-milestone-list.html`
- `pipes/project/templates/project-model-detail.html`
- `pipes/project/templates/project-model-list.html`
- `pipes/project/templates/project-model-run-detail.html`
- `pipes/project/templates/project-overview.html`
- `pipes/project/templates/project-pipeline.html`
- `pipes/project/templates/project-run-detail.html`
- `pipes/project/templates/project-run-list.html`
- `pipes/project/templates/project-task-detail.html`
- `pipes/project/templates/project-task-list.html`
- `pipes/project/templates/project-team-detail.html`
- `pipes/project/templates/project-team-list.html`
- `pipes/project/templates/project-timeline.html`
- `pipes/project/tests/test_entity_access_group_views.py`
- `pipes/project/tests/test_entity_pipeline_timeline_views.py`
- `pipes/project/tests/test_pipeline_api.py`
- `pipes/project/tests/test_project_dataset_views.py`
- `pipes/project/tests/test_project_delete_view.py`
- `pipes/project/tests/test_project_list_view.py`
- `pipes/project/tests/test_project_milestone_list_view.py`
- `pipes/project/tests/test_project_model_detail_view.py`
- `pipes/project/tests/test_project_model_list_view.py`
- `pipes/project/tests/test_project_model_run_views.py`
- `pipes/project/tests/test_project_overview_view.py`
- `pipes/project/tests/test_project_run_list_view.py`
- `pipes/project/tests/test_project_run_viewer.py`
- `pipes/project/tests/test_project_task_views.py`
- `pipes/project/tests/test_project_team_detail_view.py`
- `pipes/project/tests/test_project_team_list_view.py`

**Modified:**
- `pipes/project/views/__init__.py` — add 25 Project* imports
- `pipes/project/urls.py` — add all project + API URL patterns
- `pipes/family/views/__init__.py` — retain only SetFamilyView
- `pipes/family/urls.py` — retain only set-family/ route
- `pipes/project/static/css/myproject.css` — append .proj-info-table rules
- `pipes/catalog/static/css/catalog.css` — append .proj-info-table rules
- ADRs 0006, 0007, 0009, 0010, 0011
- `CLAUDE.md`

**Deleted:**
- `pipes/family/apis/PipelineLoadAPI.py`
- `pipes/family/apis/PipelineSaveAPI.py`
- `pipes/family/apis/PipelineMetadataAPI.py`
- `pipes/family/apis/ProjectRunLoadAPI.py`
- `pipes/family/apis/ProjectRunSaveAPI.py`
- `pipes/family/views/ProjectAccessGroupListView.py` (and all other Project* views)
- All 20 `pipes/family/templates/project-*.html`
- All 16 moved test files from `pipes/family/tests/`
- `pipes/family/static/css/family.css`

---

### Task 1: Move APIs to myproject

**Files:**
- Create: `pipes/project/apis/__init__.py`
- Create: `pipes/project/apis/PipelineLoadAPI.py` (copy from `pipes/family/apis/PipelineLoadAPI.py`)
- Create: `pipes/project/apis/PipelineSaveAPI.py`
- Create: `pipes/project/apis/PipelineMetadataAPI.py`
- Create: `pipes/project/apis/ProjectRunLoadAPI.py`
- Create: `pipes/project/apis/ProjectRunSaveAPI.py`
- Delete: all 5 files in `pipes/family/apis/` except `__init__.py`

**Interfaces:**
- Produces: `pipes.project.apis.PipelineLoadAPI.PipelineLoadAPI`, `PipelineSaveAPI`, `PipelineMetadataAPI`, `ProjectRunLoadAPI`, `ProjectRunSaveAPI` — consumed by Task 3 (urls.py)

- [ ] **Step 1: Create the apis directory and copy API files**

```bash
mkdir -p pipes/project/apis
touch pipes/project/apis/__init__.py
cp pipes/family/apis/PipelineLoadAPI.py pipes/project/apis/PipelineLoadAPI.py
cp pipes/family/apis/PipelineSaveAPI.py pipes/project/apis/PipelineSaveAPI.py
cp pipes/family/apis/PipelineMetadataAPI.py pipes/project/apis/PipelineMetadataAPI.py
cp pipes/family/apis/ProjectRunLoadAPI.py pipes/project/apis/ProjectRunLoadAPI.py
cp pipes/family/apis/ProjectRunSaveAPI.py pipes/project/apis/ProjectRunSaveAPI.py
```

- [ ] **Step 2: Verify the copied files have no `pipes.family.views` or `pipes.family.apis` imports to update**

```bash
grep -rn "from pipes.family" pipes/project/apis/
```

Expected: no output (API files only import from `pipes.domain`, `pipes.access`, `pipes.diagram`, `pipes.family.models` — those stay in family, so no changes needed).

- [ ] **Step 3: Delete the old API files from family (keep `__init__.py`)**

```bash
rm pipes/family/apis/PipelineLoadAPI.py
rm pipes/family/apis/PipelineSaveAPI.py
rm pipes/family/apis/PipelineMetadataAPI.py
rm pipes/family/apis/ProjectRunLoadAPI.py
rm pipes/family/apis/ProjectRunSaveAPI.py
```

- [ ] **Step 4: Commit**

```bash
git add pipes/project/apis/
git add -u pipes/family/apis/
git commit -m "refactor: move pipeline and project run APIs from family to myproject"
```

---

### Task 2: Move Project* views to myproject

**Files:**
- Create: `pipes/project/views/Project*.py` — 25 files (copy from `pipes/family/views/`)
- Modify: `pipes/project/views/ProjectOverviewView.py` — no import change needed (imports `pipes.family.models` which stays in family)
- Delete: all 25 `pipes/family/views/Project*.py` files
- Modify: `pipes/project/views/__init__.py` — add 25 Project* imports
- Modify: `pipes/family/views/__init__.py` — retain only SetFamilyView

**Interfaces:**
- Produces: `pipes.project.views.ProjectListView`, etc. — all 25 classes consumed by Task 3

- [ ] **Step 1: Copy all 25 Project* view files**

```bash
for f in pipes/family/views/Project*.py; do cp "$f" pipes/project/views/; done
```

- [ ] **Step 2: Verify no `pipes.family.views` self-imports in the copied files**

```bash
grep -rn "from pipes.family.views\|from pipes.family.apis" pipes/project/views/
```

Expected: no output.

- [ ] **Step 3: Update `pipes/project/views/__init__.py`**

Replace the entire file with:

```python
from .MyProjectView import MyProjectView
from .ProjectAccessGroupListView import ProjectAccessGroupListView
from .ProjectAccessRoleListView import ProjectAccessRoleListView
from .ProjectDatasetDeleteView import ProjectDatasetDeleteView
from .ProjectDatasetDetailView import ProjectDatasetDetailView
from .ProjectDatasetListView import ProjectDatasetListView
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectModelDeleteView import ProjectModelDeleteView
from .ProjectModelDetailView import ProjectModelDetailView
from .ProjectModelListView import ProjectModelListView
from .ProjectModelRunDeleteView import ProjectModelRunDeleteView
from .ProjectModelRunDetailView import ProjectModelRunDetailView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectRunDeleteView import ProjectRunDeleteView
from .ProjectRunDetailView import ProjectRunDetailView
from .ProjectRunListView import ProjectRunListView
from .ProjectTaskDeleteView import ProjectTaskDeleteView
from .ProjectTaskDetailView import ProjectTaskDetailView
from .ProjectTaskListView import ProjectTaskListView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 4: Update `pipes/family/views/__init__.py`**

Replace the entire file with:

```python
from .SetFamilyView import SetFamilyView
```

- [ ] **Step 5: Delete the old Project* view files from family**

```bash
rm pipes/family/views/ProjectAccessGroupListView.py
rm pipes/family/views/ProjectAccessRoleListView.py
rm pipes/family/views/ProjectDatasetDeleteView.py
rm pipes/family/views/ProjectDatasetDetailView.py
rm pipes/family/views/ProjectDatasetListView.py
rm pipes/family/views/ProjectDeleteView.py
rm pipes/family/views/ProjectListView.py
rm pipes/family/views/ProjectMilestoneListView.py
rm pipes/family/views/ProjectModelDeleteView.py
rm pipes/family/views/ProjectModelDetailView.py
rm pipes/family/views/ProjectModelListView.py
rm pipes/family/views/ProjectModelRunDeleteView.py
rm pipes/family/views/ProjectModelRunDetailView.py
rm pipes/family/views/ProjectOverviewView.py
rm pipes/family/views/ProjectPipelineView.py
rm pipes/family/views/ProjectRunDeleteView.py
rm pipes/family/views/ProjectRunDetailView.py
rm pipes/family/views/ProjectRunListView.py
rm pipes/family/views/ProjectTaskDeleteView.py
rm pipes/family/views/ProjectTaskDetailView.py
rm pipes/family/views/ProjectTaskListView.py
rm pipes/family/views/ProjectTeamDetailView.py
rm pipes/family/views/ProjectTeamListView.py
rm pipes/family/views/ProjectTimelineView.py
```

- [ ] **Step 6: Commit**

```bash
git add pipes/project/views/
git add -u pipes/family/views/
git commit -m "refactor: move Project* views from family to myproject"
```

---

### Task 3: Update URLs — move project patterns to myproject, slim family

**Files:**
- Modify: `pipes/project/urls.py`
- Modify: `pipes/family/urls.py`

**Interfaces:**
- Consumes: all 25 `pipes.project.views.Project*` classes (Task 2), all 5 `pipes.project.apis.*` classes (Task 1)

- [ ] **Step 1: Replace `pipes/project/urls.py` with all project + API patterns**

```python
from django.urls import path

from .views import MyProjectView
from pipes.project.apis.PipelineLoadAPI import PipelineLoadAPI
from pipes.project.apis.PipelineSaveAPI import PipelineSaveAPI
from pipes.project.apis.PipelineMetadataAPI import PipelineMetadataAPI
from pipes.project.apis.ProjectRunLoadAPI import ProjectRunLoadAPI
from pipes.project.apis.ProjectRunSaveAPI import ProjectRunSaveAPI
from pipes.project.views import (
    ProjectAccessGroupListView,
    ProjectAccessRoleListView,
    ProjectDatasetDeleteView,
    ProjectDatasetDetailView,
    ProjectDatasetListView,
    ProjectDeleteView,
    ProjectListView,
    ProjectMilestoneListView,
    ProjectModelDeleteView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectModelRunDeleteView,
    ProjectModelRunDetailView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectRunDeleteView,
    ProjectRunDetailView,
    ProjectRunListView,
    ProjectTaskDeleteView,
    ProjectTaskDetailView,
    ProjectTaskListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
    ProjectTimelineView,
)

urlpatterns = [
    path('myproject/', MyProjectView.as_view(), name='myproject'),

    path("api/pipeline/<int:project_pk>/",
         PipelineLoadAPI.as_view(), name="api_pipeline_load"),
    path("api/pipeline/<int:project_pk>/save/",
         PipelineSaveAPI.as_view(), name="api_pipeline_save"),
    path("api/pipeline/metadata/<int:entity_pk>/",
         PipelineMetadataAPI.as_view(), name="api_pipeline_metadata"),

    path("api/projectrun/<int:run_pk>/",
         ProjectRunLoadAPI.as_view(), name="api_projectrun_load"),
    path("api/projectrun/<int:run_pk>/save/",
         ProjectRunSaveAPI.as_view(), name="api_projectrun_save"),

    path("myproject/projects/",
         ProjectListView.as_view(), name="project_list"),
    path("myproject/milestones/",
         ProjectMilestoneListView.as_view(), name="project_milestone_list"),
    path("project/<int:pk>/overview/",
         ProjectOverviewView.as_view(), name="project_overview"),
    path("project/<int:pk>/pipeline/",
         ProjectPipelineView.as_view(), name="entity_pipeline"),
    path("project/<int:pk>/timeline/",
         ProjectTimelineView.as_view(), name="entity_timeline"),
    path("project/<int:pk>/models/",
         ProjectModelListView.as_view(), name="project_model_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/",
         ProjectModelDetailView.as_view(), name="project_model_detail"),
    path("project/<int:project_pk>/models/<int:model_pk>/delete/",
         ProjectModelDeleteView.as_view(), name="project_model_delete"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/",
         ProjectModelRunDetailView.as_view(), name="project_model_run_detail"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/delete/",
         ProjectModelRunDeleteView.as_view(), name="project_model_run_delete"),
    path("project/<int:pk>/datasets/",
         ProjectDatasetListView.as_view(), name="project_dataset_list"),
    path("project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/",
         ProjectDatasetDetailView.as_view(), name="project_dataset_detail"),
    path("project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/delete/",
         ProjectDatasetDeleteView.as_view(), name="project_dataset_delete"),
    path("project/<int:pk>/tasks/",
         ProjectTaskListView.as_view(), name="project_task_list"),
    path("project/<int:project_pk>/tasks/<int:task_pk>/",
         ProjectTaskDetailView.as_view(), name="project_task_detail"),
    path("project/<int:project_pk>/tasks/<int:task_pk>/delete/",
         ProjectTaskDeleteView.as_view(), name="project_task_delete"),
    path("project/<int:pk>/runs/",
         ProjectRunListView.as_view(), name="project_run_list"),
    path("project/<int:project_pk>/runs/<int:run_pk>/",
         ProjectRunDetailView.as_view(), name="project_run_detail"),
    path("project/<int:pk>/runs/<int:run_pk>/delete/",
         ProjectRunDeleteView.as_view(), name="project_run_delete"),
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:pk>/groups/",
         ProjectAccessGroupListView.as_view(), name="project_access_group_list"),
    path("project/<int:pk>/roles/",
         ProjectAccessRoleListView.as_view(), name="project_access_role_list"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 2: Replace `pipes/family/urls.py` with only the set-family route**

```python
from django.urls import path

from pipes.family.views import SetFamilyView

urlpatterns = [
    path("set-family/", SetFamilyView.as_view(), name="set_family"),
]
```

- [ ] **Step 3: Run a quick Django check to verify URL resolution**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Commit**

```bash
git add pipes/project/urls.py pipes/family/urls.py
git commit -m "refactor: move project URL patterns from family to myproject"
```

---

### Task 4: Move templates to myproject and update CSS references

**Files:**
- Create: all 20 `pipes/project/templates/project-*.html` (copy from `pipes/family/templates/`)
- Modify: all moved templates — replace `{% static 'css/family.css' %}` with `{% static 'css/myproject.css' %}`
- Delete: all 20 `pipes/family/templates/project-*.html`

- [ ] **Step 1: Copy all project templates**

```bash
for f in pipes/family/templates/project-*.html; do cp "$f" pipes/project/templates/; done
```

- [ ] **Step 2: Update all CSS references in the copied templates**

```bash
sed -i '' "s|{% static 'css/family.css' %}|{% static 'css/myproject.css' %}|g" pipes/project/templates/project-*.html
```

- [ ] **Step 3: Verify the replacement**

```bash
grep -rn "family.css" pipes/project/templates/
```

Expected: no output.

- [ ] **Step 4: Delete old templates from family**

```bash
rm pipes/family/templates/project-*.html
```

- [ ] **Step 5: Verify no project templates remain in family**

```bash
ls pipes/family/templates/
```

Expected: only any non-project templates (there should be none left — the directory may be empty).

- [ ] **Step 6: Commit**

```bash
git add pipes/project/templates/
git add -u pipes/family/templates/
git commit -m "refactor: move project templates from family to myproject, update CSS references"
```

---

### Task 5: Migrate CSS — move .proj-info-table rules, delete family.css

**Files:**
- Modify: `pipes/project/static/css/myproject.css` — append `.proj-info-table` rules
- Modify: `pipes/catalog/static/css/catalog.css` — append `.proj-info-table` rules
- Delete: `pipes/family/static/css/family.css`

- [ ] **Step 1: Append `.proj-info-table` rules to `myproject.css`**

Add to the end of `pipes/project/static/css/myproject.css`:

```css
.proj-info-table td {
  font-size: 0.875rem;
  vertical-align: middle;
  border-color: #dee2e6 !important;
}

.proj-info-table td.section-header {
  height: 6rem;
  vertical-align: bottom;
  padding-bottom: 0.5rem;
}
```

- [ ] **Step 2: Append the same rules to `catalog.css`**

Add to the end of `pipes/catalog/static/css/catalog.css`:

```css
.proj-info-table td {
  font-size: 0.875rem;
  vertical-align: middle;
  border-color: #dee2e6 !important;
}

.proj-info-table td.section-header {
  height: 6rem;
  vertical-align: bottom;
  padding-bottom: 0.5rem;
}
```

- [ ] **Step 3: Verify catalog templates already load catalog.css (no change needed)**

```bash
grep -n "catalog.css" pipes/catalog/templates/catalog-dataset-detail.html pipes/catalog/templates/catalog-model-detail.html
```

Expected: both files show a `<link rel="stylesheet" href="{% static 'css/catalog.css' %}">` line.

- [ ] **Step 4: Delete family.css**

```bash
rm pipes/family/static/css/family.css
```

- [ ] **Step 5: Verify no remaining references to family.css**

```bash
grep -rn "family.css" pipes/
```

Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add pipes/project/static/css/myproject.css
git add pipes/catalog/static/css/catalog.css
git add -u pipes/family/static/css/family.css
git commit -m "refactor: move proj-info-table CSS from family.css to myproject.css and catalog.css, delete family.css"
```

---

### Task 6: Move tests to myproject

**Files:**
- Create: 16 test files in `pipes/project/tests/` (copy from `pipes/family/tests/`)
- Delete: those same 16 files from `pipes/family/tests/`

Note: None of the test files import from `pipes.family.views` or `pipes.family.apis` — they import `pipes.family.models`, `pipes.family.contrib.*`, and `pipes.domain.*`, all of which stay in `family`. So no import changes are needed in the test files.

- [ ] **Step 1: Copy the 16 test files**

```bash
cp pipes/family/tests/test_entity_access_group_views.py pipes/project/tests/
cp pipes/family/tests/test_entity_pipeline_timeline_views.py pipes/project/tests/
cp pipes/family/tests/test_pipeline_api.py pipes/project/tests/
cp pipes/family/tests/test_project_dataset_views.py pipes/project/tests/
cp pipes/family/tests/test_project_delete_view.py pipes/project/tests/
cp pipes/family/tests/test_project_list_view.py pipes/project/tests/
cp pipes/family/tests/test_project_milestone_list_view.py pipes/project/tests/
cp pipes/family/tests/test_project_model_detail_view.py pipes/project/tests/
cp pipes/family/tests/test_project_model_list_view.py pipes/project/tests/
cp pipes/family/tests/test_project_model_run_views.py pipes/project/tests/
cp pipes/family/tests/test_project_overview_view.py pipes/project/tests/
cp pipes/family/tests/test_project_run_list_view.py pipes/project/tests/
cp pipes/family/tests/test_project_run_viewer.py pipes/project/tests/
cp pipes/family/tests/test_project_task_views.py pipes/project/tests/
cp pipes/family/tests/test_project_team_detail_view.py pipes/project/tests/
cp pipes/family/tests/test_project_team_list_view.py pipes/project/tests/
```

- [ ] **Step 2: Verify no `pipes.family.views` or `pipes.family.apis` imports in copied tests**

```bash
grep -rn "from pipes.family.views\|from pipes.family.apis" pipes/project/tests/
```

Expected: no output.

- [ ] **Step 3: Run the moved tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.myproject --settings pipes.settings.local
```

Expected: all tests pass (same tests, same imports — just in a new location).

- [ ] **Step 4: Delete the test files from family**

```bash
rm pipes/family/tests/test_entity_access_group_views.py
rm pipes/family/tests/test_entity_pipeline_timeline_views.py
rm pipes/family/tests/test_pipeline_api.py
rm pipes/family/tests/test_project_dataset_views.py
rm pipes/family/tests/test_project_delete_view.py
rm pipes/family/tests/test_project_list_view.py
rm pipes/family/tests/test_project_milestone_list_view.py
rm pipes/family/tests/test_project_model_detail_view.py
rm pipes/family/tests/test_project_model_list_view.py
rm pipes/family/tests/test_project_model_run_views.py
rm pipes/family/tests/test_project_overview_view.py
rm pipes/family/tests/test_project_run_list_view.py
rm pipes/family/tests/test_project_run_viewer.py
rm pipes/family/tests/test_project_task_views.py
rm pipes/family/tests/test_project_team_detail_view.py
rm pipes/family/tests/test_project_team_list_view.py
```

- [ ] **Step 5: Run the family tests to verify the remaining ones still pass**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local
```

Expected: all remaining family tests pass (`test_base_validator`, `test_context_processor`, `test_default_validator`, `test_set_family_view`, `test_sync_families`).

- [ ] **Step 6: Commit**

```bash
git add pipes/project/tests/
git add -u pipes/family/tests/
git commit -m "refactor: move project and API tests from family to myproject"
```

---

### Task 7: Full test run and verification

- [ ] **Step 1: Run the complete test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass, 0 errors, 0 failures.

- [ ] **Step 2: Run Django system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Verify no remaining references to `pipes.family.views.Project*` or `pipes.family.apis`**

```bash
grep -rn "from pipes.family.views import\|from pipes.family.apis import" pipes/ --include="*.py" | grep -v "__pycache__"
```

Expected: no output.

- [ ] **Step 4: Commit any fixes if needed, then tag the refactor complete**

```bash
git commit -m "refactor: family→myproject relocation complete" --allow-empty
```

---

### Task 8: Update documentation

**Files:**
- Modify: `CLAUDE.md`
- Modify: `docs/ADRs/0006-family-contrib.md`
- Modify: `docs/ADRs/0007-default-family.md`
- Modify: `docs/ADRs/0009-pipeline-viewer.md`
- Modify: `docs/ADRs/0010-project-run-viewer.md`
- Modify: `docs/ADRs/0011-family-context.md`

- [ ] **Step 1: Update `CLAUDE.md` — project structure tree**

In the project structure tree under `pipes/`:
- Change the `family/` entry to reflect it no longer contains `views/Project*`, `templates/project-*.html`, or `tests/test_project_*`; keep `views/SetFamilyView`, `templates/` (empty or removed), `tests/` for validator/family tests
- Change the `myproject/` entry to reflect it now contains `views/` (MyProjectView + all Project* views), `apis/` (all 5 pipeline/run APIs), `templates/` (myproject.html + all project-*.html), `tests/` (myproject tests + all project tests), `static/css/myproject.css`

In the "Key domain apps" section:
- Under `family`: remove references to Project* views, project templates, project tests; keep validator, models, context_processors, utils, management, contrib, `SetFamilyView`, `set-family/` URL
- Under `myproject`: add references to `Project*` views, all project URL patterns, all 5 APIs, all project templates, `myproject.css`

Also update the `family/` bullet in the project structure to remove `static/css/family.css`.

- [ ] **Step 2: Update ADR 0006 (`docs/ADRs/0006-family-contrib.md`)**

Update the `**Updated:**` date to 2026-06-24. Update any references to project views being in `pipes/family/views/` to `pipes/project/views/`. Remove any mention of `pipes/family/templates/project-*.html` and replace with `pipes/project/templates/project-*.html`.

- [ ] **Step 3: Update ADR 0007 (`docs/ADRs/0007-default-family.md`)**

Update the `**Updated:**` date to 2026-06-24. Change all view location references from `pipes/family/views/` to `pipes/project/views/`. Change template location references from `pipes/family/templates/` to `pipes/project/templates/`. Change test location references from `pipes/family/tests/` to `pipes/project/tests/`.

- [ ] **Step 4: Update ADR 0009 (`docs/ADRs/0009-pipeline-viewer.md`)**

Update the `**Updated:**` date to 2026-06-24. Change `PipelineLoadAPI`, `PipelineSaveAPI`, `PipelineMetadataAPI` location from `pipes/family/apis/` to `pipes/project/apis/`.

- [ ] **Step 5: Update ADR 0010 (`docs/ADRs/0010-project-run-viewer.md`)**

Update the `**Updated:**` date to 2026-06-24. Change `ProjectRunLoadAPI` and `ProjectRunSaveAPI` location from `pipes/family/apis/` to `pipes/project/apis/`.

- [ ] **Step 6: Update ADR 0011 (`docs/ADRs/0011-family-context.md`)**

Update the `**Updated:**` date to 2026-06-24. Update references to `ProjectListView`, `ProjectMilestoneListView`, and other project views from `pipes/family/views/` to `pipes/project/views/`.

- [ ] **Step 7: Commit documentation updates**

```bash
git add CLAUDE.md docs/ADRs/0006-family-contrib.md docs/ADRs/0007-default-family.md docs/ADRs/0009-pipeline-viewer.md docs/ADRs/0010-project-run-viewer.md docs/ADRs/0011-family-context.md
git commit -m "docs: update CLAUDE.md and ADRs to reflect family→myproject refactor"
```
