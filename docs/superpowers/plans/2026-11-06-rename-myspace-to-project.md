# Rename `myspace` App to `project` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rename the Django app `pipes/myspace` to `pipes/project` (directory, Python module path, `AppConfig`, app_label all become `project`), while renaming the personal-dashboard *surface* (URL prefixes, url-pattern names, section strings, CSS/template/static assets that represent "my personal project space") from `myspace`/`MySpace` to `myproject`/`MyProject`, everywhere across the codebase — including in other apps (`access`, `config`, `diagram`) that reference this surface by URL prefix or section string.

**Architecture:** This is a pure rename — no behavior, schema, or URL *shape* changes beyond the literal string substitution of `myspace`→`project` (module/app level) or `myspace`→`myproject` (surface/URL level). There is no Django migration involved: `pipes/myspace` has no `migrations/` directory (it is a view/API-only app with no models), and app_label is not persisted in any migration-tracked table (no ContentType rows reference this app_label since it owns no models). The app_label change is therefore safe with no data migration.

**Tech Stack:** Django (app config, URLs, templates, static files), pytest/Django test runner via docker-compose.

**Spec:** No separate spec doc — the user's requirements, captured directly in conversation:
- App directory/module/app_label: `myspace` → `project` (full rename).
- Personal-dashboard surface naming (URLs, templates, CSS, section strings) in this app AND every other app that references it: `myspace`/`MySpace` → `myproject`/`MyProject` (NOT `project`, to avoid clashing with the pre-existing `Project*` domain vocabulary).
- `pipes/assistant/tools/myspace.py` → `pipes/assistant/tools/project.py` (rename file + update imports/tests).
- Historical plan/spec docs under `docs/superpowers/plans/` and `docs/superpowers/specs/` that mention `myspace`: update references too.
- No DB migration exists or is needed.

## Global Constraints

- App directory becomes `pipes/project/`; Python import path `pipes.project`; `AppConfig` class `ProjectConfig` with `name = "pipes.project"` (app_label defaults to `project`).
- Every "my personal space" URL prefix and url-pattern name changes `myspace` → `myproject` (e.g. `myspace/` → `myproject/`, `myspace_config_record_list` → `myproject_config_record_list`), in `pipes/project/urls.py`, `pipes/access/urls.py`, `pipes/config/urls.py`, `pipes/diagram/urls.py`, and all `_section_from_request`/section-string helpers (`access/views/AccessGroupListView.py`, `access/views/AccessRoleListView.py`, `config/views/ConfigRecordListView.py`, `config/views/ConfigRecordUpdateView.py`, `config/views/ConfigRecordDeleteView.py`).
- Dashboard view/template/CSS/partial renamed per user's choice: class `MyspaceView` → `MyProjectView`, template `myspace.html` → `myproject.html`, CSS `static/css/myspace.css` → `static/css/myproject.css`, left-sidebar partial `myspace-left-sidebar.html` → `myproject-left-sidebar.html`, right-sidebar partial `myspace-right-sidebar.html` → `myproject-right-sidebar.html`, url name `myspace` → `myproject` (home redirect, login redirect, nav link all follow).
- `doc_page_slug = "myspace"` in the dashboard view becomes `"myproject"` — this is a Wagtail `SideDoc` slug lookup key, not itself data-migrated (no fixture/migration seeds a `SideDoc` with slug `myspace` in this repo; verify during Task 1).
- `pipes/assistant/tools/myspace.py` → `pipes/assistant/tools/project.py`; update its two importers (`pipes/assistant/consumer.py`, `pipes/assistant/tests/test_tools.py`).
- `INSTALLED_APPS` entry in `pipes/settings/base.py`: `"pipes.myspace"` → `"pipes.project"`.
- `LOGIN_REDIRECT_URL` in `pipes/settings/base.py`: `/myspace/` → `/myproject/`.
- CLAUDE.md and `docs/claude/02-project-structures.md` module docs updated per CLAUDE.md §5 (documentation maintenance) — these are checked-in project instructions and describe current system state, so they get the same rename.
- ADRs (`docs/ADRs/0003, 0004, 0005, 0007, 0009, 0010, 0011, 0012, 0015, 0017, 0020, 0026`) updated per CLAUDE.md §4/§5 — ADRs describe the current system, not history, so every `myspace`/`MySpace`/`pipes.myspace` reference in them is updated to the new names (`myproject`/`MyProject`/`pipes.project` as appropriate per context — module-path references become `pipes.project`, URL/section/surface references become `myproject`).
- Historical plan/spec docs (`docs/superpowers/plans/*.md`, `docs/superpowers/specs/*.md`) also get `myspace`→reflect-new-name updates, per explicit user instruction overriding the general "don't rewrite history" default.
- No functional/behavioral change: every URL that resolved before must resolve to the same view after, just under the new path/name. No new routes, no removed routes, no changed permissions.

## Review Focus

- **Stale imports left behind:** any `from pipes.myspace...` or `import pipes.myspace` left after the rename causes an immediate `ModuleNotFoundError` at Django startup — covered by Task 7's full-test-suite run and a final repo-wide grep in Task 8.
- **Template `{% include %}` / `{% static %}` path drift:** a template still referencing the old `myspace-left-sidebar.html`/`myspace.css` filenames renders a 404/missing-include at runtime, not a test failure necessarily, since Django template loading can silently vary — covered explicitly by grepping template-only names in Task 4/8, not just Python imports.
- **URL name drift in `reverse()`/`{% url %}` call sites outside the renamed files:** e.g. `pipes/home/views.py:redirect('myspace')`, `pipes/home/templates/base.html` `{% url 'myspace' %}`, `pipes/accounts/views/LoginView.py` hardcoded `'/myspace/'` string (not a `reverse()` call, so a url-name rename won't break it, but it will silently redirect to a now-stale path) — all three are explicitly listed as files to touch in Task 6.
- **App-label-dependent lookups elsewhere in the codebase** (e.g. `ContentType.objects.get_for_model` behavior is unaffected since no models live in this app, but any hardcoded string `"myspace"` passed into `apps.get_app_config('myspace')` or similar would break) — checked via grep in Task 8; none found in current codebase per repo search, but the final grep step re-verifies after all edits.
- **Docs-registry / Wagtail `SideDoc` slug `"myspace"`** — if a `SideDoc` row with that slug exists in the (external, non-migration-seeded) database, renaming `doc_page_slug` to `"myproject"` breaks that lookup for existing deployments until someone updates the CMS row; flagged as a deployment note in Task 2, not something a migration can fix since `SideDoc` content is live CMS data, not code.

---

### Task 1: Rename the app directory, module path, and `AppConfig`

**Files:**
- Rename directory: `pipes/myspace/` → `pipes/project/` (git mv, preserves all subfiles)
- Modify: `pipes/project/apps.py`
- Modify: `pipes/settings/base.py` (`INSTALLED_APPS` entry, `LOGIN_REDIRECT_URL`)
- Modify: `pipes/urls.py` (include path)
- Modify: `pipes/project/urls.py` (all internal `from pipes.myspace...` imports)
- Modify: `pipes/project/tests/test_impact_apis.py` (the one test with a hardcoded `pipes.myspace...` patch target)

**Interfaces:**
- Produces: Python package `pipes.project`, importable as `from pipes.project.views import ...` / `from pipes.project.apis import ...`. `AppConfig` class name `ProjectConfig`, app_label `project` (Django default from `name = "pipes.project"`).

- [ ] **Step 1: Move the directory with git mv**

```bash
git mv pipes/myspace pipes/project
```

- [ ] **Step 2: Rename the AppConfig class in `pipes/project/apps.py`**

```python
from django.apps import AppConfig


class ProjectConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.project"
```

- [ ] **Step 3: Update `INSTALLED_APPS` and `LOGIN_REDIRECT_URL` in `pipes/settings/base.py`**

Change `"pipes.myspace"` → `"pipes.project"` in the `INSTALLED_APPS` list (around line 77), and `LOGIN_REDIRECT_URL = "/myspace/"` → `LOGIN_REDIRECT_URL = "/myproject/"` (around line 299 — the URL *path* changes to `myproject` per the Global Constraints surface rename, even though the Python app is `project`).

- [ ] **Step 4: Update the include path in `pipes/urls.py`**

Change `path("", include("pipes.myspace.urls"))` → `path("", include("pipes.project.urls"))` (around line 28).

- [ ] **Step 5: Update internal imports in `pipes/project/urls.py`**

Every `from pipes.myspace.apis...` and `from pipes.myspace.views...` import line becomes `from pipes.project.apis...` / `from pipes.project.views...`. (URL path strings and url-pattern `name=` values are NOT touched in this step — that's Task 2.)

- [ ] **Step 6: Update the hardcoded patch target in `pipes/project/tests/test_impact_apis.py`**

Line `with patch('pipes.myspace.apis.ImpactApplyAPI.ImpactAnalyzer') as MockAnalyzer:` → `with patch('pipes.project.apis.ImpactApplyAPI.ImpactAnalyzer') as MockAnalyzer:`.

- [ ] **Step 7: Run Django's check command to catch import/app-loading errors early**

Run: `docker compose exec app python manage.py check --settings pipes.settings.local`
Expected: no `ModuleNotFoundError` or `ImproperlyConfigured` errors (there will likely still be errors about missing templates/URL names from later tasks — only confirm the app itself loads, i.e. no error mentioning `pipes.myspace` or `pipes.project` app loading).

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "refactor: rename myspace app to project (directory, module, app_label)"
```

---

### Task 2: Rename the `myproject` surface — dashboard view, template, CSS, sidebar partials, URL name

**Files:**
- Modify: `pipes/project/views/MyspaceView.py` → rename file to `pipes/project/views/MyProjectView.py`
- Modify: `pipes/project/views/__init__.py`
- Modify: `pipes/project/urls.py` (dashboard route only: path + name)
- Rename: `pipes/project/templates/myspace.html` → `pipes/project/templates/myproject.html`
- Rename: `pipes/project/templates/myspace-left-sidebar.html` → `pipes/project/templates/myproject-left-sidebar.html`
- Rename: `pipes/project/templates/myspace-right-sidebar.html` → `pipes/project/templates/myproject-right-sidebar.html`
- Rename: `pipes/project/static/css/myspace.css` → `pipes/project/static/css/myproject.css`
- Modify: all templates in `pipes/project/templates/*.html` that `{% static 'css/myspace.css' %}` or `{% include "myspace-left-sidebar.html" %}`

**Interfaces:**
- Consumes: `pipes.project` module path from Task 1.
- Produces: url name `myproject` (resolves to `MyProjectView`), template name `myproject.html`, static path `css/myproject.css`, includable partials `myproject-left-sidebar.html` / `myproject-right-sidebar.html` — these exact names are what Task 3 (access/config/diagram apps) and Task 6 (home/login/base) reference.

- [ ] **Step 1: Rename the view file and class**

```bash
git mv pipes/project/views/MyspaceView.py pipes/project/views/MyProjectView.py
```

In `MyProjectView.py`, rename class `MyspaceView` → `MyProjectView`, `template_name = "myspace.html"` → `"myproject.html"`, `doc_page_slug = "myspace"` → `"myproject"`.

- [ ] **Step 2: Update `pipes/project/views/__init__.py`**

Change the import/export of `MyspaceView` to `MyProjectView`.

- [ ] **Step 3: Rename templates and static file with git mv**

```bash
git mv pipes/project/templates/myspace.html pipes/project/templates/myproject.html
git mv pipes/project/templates/myspace-left-sidebar.html pipes/project/templates/myproject-left-sidebar.html
git mv pipes/project/templates/myspace-right-sidebar.html pipes/project/templates/myproject-right-sidebar.html
git mv pipes/project/static/css/myspace.css pipes/project/static/css/myproject.css
```

- [ ] **Step 4: Update `myproject.html`'s own self-references**

In the renamed `myproject.html`: `{% static 'css/myspace.css' %}` → `{% static 'css/myproject.css' %}`; `{% url 'myspace' %}` → `{% url 'myproject' %}`; `{% include "myspace-left-sidebar.html" %}` → `{% include "myproject-left-sidebar.html" %}`; `{% block title %}MySpace | PIPES{% endblock title %}` → `MyProject | PIPES`; breadcrumb text (already says "MyProject" per the existing commit history — verify and leave as-is if already correct).

- [ ] **Step 5: Update every other template under `pipes/project/templates/*.html`**

Every `project-*.html` template in this directory that has `<link rel="stylesheet" href="{% static 'css/myspace.css' %}">` → `{% static 'css/myproject.css' %}`, and any `{% include "myspace-left-sidebar.html" %}` → `{% include "myproject-left-sidebar.html" %}`.

- [ ] **Step 6: Update the dashboard route in `pipes/project/urls.py`**

`path('myspace/', MyspaceView.as_view(), name='myspace')` → `path('myproject/', MyProjectView.as_view(), name='myproject')`. Update the `MyspaceView` import to `MyProjectView` (from Step 2's `__init__.py` export).

- [ ] **Step 7: Run Django check**

Run: `docker compose exec app python manage.py check --settings pipes.settings.local`
Expected: no errors referencing `MyspaceView`, `myspace.html`, or `myspace-left-sidebar.html`.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "refactor: rename myspace dashboard surface to myproject (view/template/css/partials)"
```

---

### Task 3: Rename the remaining `myspace/` routes inside `pipes/project/urls.py` and their url names

**Files:**
- Modify: `pipes/project/urls.py` (all remaining `path('myspace/...')` entries and any url-pattern `name=` starting with `myspace_` — note: this app's non-dashboard routes use `project_*` names already, e.g. `project_list`, `project_overview`; only the *path strings* `myspace/projects/` and `myspace/milestones/` carry the literal prefix, not the names)

**Interfaces:**
- Consumes: Task 2's `myproject` URL name convention.
- Produces: path prefixes `myproject/projects/`, `myproject/milestones/` replacing `myspace/projects/`, `myspace/milestones/`. URL pattern *names* in this file (`project_list`, `project_milestone_list`, `project_overview`, etc.) are unchanged — they already follow the `project_*` domain convention and don't collide with the app rename.

- [ ] **Step 1: Update the two remaining `myspace/` path prefixes**

`path("myspace/projects/", ProjectListView.as_view(), name="project_list")` → `path("myproject/projects/", ...)`.
`path("myspace/milestones/", ProjectMilestoneListView.as_view(), name="project_milestone_list")` → `path("myproject/milestones/", ...)`.

- [ ] **Step 2: Run Django check**

Run: `docker compose exec app python manage.py check --settings pipes.settings.local`
Expected: passes with no new errors.

- [ ] **Step 3: Commit**

```bash
git add pipes/project/urls.py
git commit -m "refactor: rename myspace/ path prefix to myproject/ in project app urls"
```

---

### Task 4: Update `access` app's section-aware URLs and helpers

**Files:**
- Modify: `pipes/access/urls.py`
- Modify: `pipes/access/views/AccessGroupListView.py`
- Modify: `pipes/access/views/AccessRoleListView.py`

**Interfaces:**
- Consumes: nothing new — these files only reference URL path strings and url-pattern names, no Python imports of `pipes.myspace`/`pipes.project`.
- Produces: url names `myproject_access_role_list`, `myproject_access_group_list`, `myproject_access_group_create`, `myproject_access_group_detail`, `myproject_access_group_update`, `myproject_access_group_delete`; section string `'myproject'` (replacing `'myspace'`) returned by `_section_from_request`.

- [ ] **Step 1: Update `pipes/access/urls.py`**

Change the "MySpace-scoped Settings" comment block to "MyProject-scoped Settings". Change path prefixes `myspace/roles/` → `myproject/roles/`, `myspace/groups/` → `myproject/groups/` (and sub-paths), and all six url-pattern `name=` values from `myspace_*` → `myproject_*`.

- [ ] **Step 2: Update `pipes/access/views/AccessGroupListView.py`**

In `_section_from_request`: `if url_name.startswith('myspace_'): return 'myspace'` → `if url_name.startswith('myproject_'): return 'myproject'`. In each of `_group_list_url`, `_group_detail_url`, `_group_create_url`, `_group_delete_url`, `_group_update_url`: `if section == 'myspace': return reverse('myspace_access_group_*')` → `if section == 'myproject': return reverse('myproject_access_group_*')`. In `get_context_data`: `if section == 'myspace': ctx['group_detail_url_name'] = 'myspace_access_group_detail'` → `'myproject'` / `'myproject_access_group_detail'`.

- [ ] **Step 3: Update `pipes/access/views/AccessRoleListView.py`**

In `get_context_data`: `if section == 'myspace': ctx['group_detail_url_name'] = 'myspace_access_group_detail'` → `'myproject'` / `'myproject_access_group_detail'`.

- [ ] **Step 4: Run the access app's existing tests**

Run: `docker compose exec app python manage.py test pipes.access --settings pipes.settings.local`
Expected: all tests PASS (no test currently asserts on the literal string `myspace_access_*`, since no access test file matched the earlier grep — this run is a regression check, not a targeted fix).

- [ ] **Step 5: Commit**

```bash
git add pipes/access/urls.py pipes/access/views/AccessGroupListView.py pipes/access/views/AccessRoleListView.py
git commit -m "refactor: rename myspace section/url names to myproject in access app"
```

---

### Task 5: Update `config` and `diagram` apps' section-aware URLs and helpers

**Files:**
- Modify: `pipes/config/urls.py`
- Modify: `pipes/config/views/ConfigRecordListView.py`
- Modify: `pipes/config/views/ConfigRecordUpdateView.py`
- Modify: `pipes/config/views/ConfigRecordDeleteView.py`
- Modify: `pipes/diagram/urls.py`
- Modify: `pipes/config/tests/test_config_list.py`
- Modify: `pipes/config/tests/test_config_record_create_view.py`
- Modify: `pipes/config/tests/test_config_record_update_view.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: url names `myproject_config_record_list`, `myproject_config_record_create`, `myproject_config_record_update`, `myproject_config_record_delete`; section string `'myproject'` (replacing `'myspace'`) from `ConfigRecordListView._section_from_request`; `diagram_record_list`/`diagram_record_create` keep their existing names but move to path prefix `myproject/diagrams/`.

- [ ] **Step 1: Update `pipes/config/urls.py`**

Change path prefix `myspace/configs/` → `myproject/configs/` (all four routes), and url-pattern `name=` values `myspace_config_record_list` → `myproject_config_record_list`, `myspace_config_record_create` → `myproject_config_record_create`, `myspace_config_record_update` → `myproject_config_record_update`, `myspace_config_record_delete` → `myproject_config_record_delete`.

- [ ] **Step 2: Update `pipes/config/views/ConfigRecordListView.py`**

In `_section_from_request`: `if url_name.startswith('myspace_'): return 'myspace'` → `'myproject_'` / `'myproject'`. In `get_queryset`: `if section == 'myspace': qs = qs.filter(family=family)` → `if section == 'myproject':`.

- [ ] **Step 3: Update `pipes/config/views/ConfigRecordUpdateView.py`**

In `_update_url`, `_list_url`, `_delete_url`: the fallback default `.get(section, 'myspace_config_record_update')` (and `_list`, `_delete` siblings) → `.get(section, 'myproject_config_record_update')` / `'myproject_config_record_list'` / `'myproject_config_record_delete'`.

- [ ] **Step 4: Update `pipes/config/views/ConfigRecordDeleteView.py`**

Same fallback-default rename: `.get(section, 'myspace_config_record_update')` → `'myproject_config_record_update'`; `.get(section, 'myspace_config_record_list')` → `'myproject_config_record_list'`.

- [ ] **Step 5: Update `pipes/diagram/urls.py`**

Path prefix `myspace/diagrams/` → `myproject/diagrams/` (both routes). The url-pattern names `diagram_record_list`/`diagram_record_create` are unchanged (they never carried the `myspace_` prefix).

- [ ] **Step 6: Update the three config test files**

Search each of `test_config_list.py`, `test_config_record_create_view.py`, `test_config_record_update_view.py` for any `reverse('myspace_config_record_*')` call or hardcoded `/myspace/configs/` path string and update to `myproject_config_record_*` / `/myproject/configs/`.

- [ ] **Step 7: Run the config app's existing tests**

Run: `docker compose exec app python manage.py test pipes.config --settings pipes.settings.local`
Expected: all tests PASS.

- [ ] **Step 8: Commit**

```bash
git add pipes/config/urls.py pipes/config/views/ConfigRecordListView.py pipes/config/views/ConfigRecordUpdateView.py pipes/config/views/ConfigRecordDeleteView.py pipes/diagram/urls.py pipes/config/tests/test_config_list.py pipes/config/tests/test_config_record_create_view.py pipes/config/tests/test_config_record_update_view.py
git commit -m "refactor: rename myspace section/url names to myproject in config and diagram apps"
```

---

### Task 6: Update cross-app references — home, login, assistant tools, family tests, docs CSS comment

**Files:**
- Modify: `pipes/home/views.py`
- Modify: `pipes/home/templates/base.html`
- Modify: `pipes/accounts/views/LoginView.py`
- Rename: `pipes/assistant/tools/myspace.py` → `pipes/assistant/tools/project.py`
- Modify: `pipes/assistant/consumer.py`
- Modify: `pipes/assistant/tests/test_tools.py`
- Modify: `pipes/family/tests/test_set_family_view.py`
- Modify: `pipes/docs/static/css/docs.css` (comment only)

**Interfaces:**
- Consumes: url name `myproject` from Task 2.
- Produces: `pipes.assistant.tools.project` module exposing the same four functions (`search_projects`, `get_project_detail`, `get_project_run_detail`, `get_model_detail`) under the new import path, consumed by `consumer.py`.

- [ ] **Step 1: Update `pipes/home/views.py`**

`return redirect('myspace')` → `return redirect('myproject')`.

- [ ] **Step 2: Update `pipes/home/templates/base.html`**

`<a href="{% url 'myspace' %}" ...>Project</a>` → `<a href="{% url 'myproject' %}" ...>Project</a>` (link text "Project" is unchanged — only the url name changes).

- [ ] **Step 3: Update `pipes/accounts/views/LoginView.py`**

`return self.get_redirect_url() or '/myspace/'` → `return self.get_redirect_url() or '/myproject/'`.

- [ ] **Step 4: Rename the assistant tools file**

```bash
git mv pipes/assistant/tools/myspace.py pipes/assistant/tools/project.py
```

No content change needed inside the file itself unless it contains a `myspace`-referencing docstring/comment — check and update any such comment to say "project" instead.

- [ ] **Step 5: Update `pipes/assistant/consumer.py`**

Four import lines `from pipes.assistant.tools.myspace import ...` → `from pipes.assistant.tools.project import ...`.

- [ ] **Step 6: Update `pipes/assistant/tests/test_tools.py`**

Five occurrences of `from pipes.assistant.tools.myspace import ...` → `from pipes.assistant.tools.project import ...`.

- [ ] **Step 7: Update `pipes/family/tests/test_set_family_view.py`**

Three `HTTP_REFERER='/myspace/...'` string literals and one `assertRedirects(response, '/myspace/projects/', ...)` → `/myproject/...` equivalents.

- [ ] **Step 8: Update the comment in `pipes/docs/static/css/docs.css`**

`/* ... other pages sharing #left-sidebar (catalog, myspace) are unaffected. */` → `(catalog, myproject)`.

- [ ] **Step 9: Run the affected test modules**

Run: `docker compose exec app python manage.py test pipes.assistant pipes.family pipes.home pipes.accounts --settings pipes.settings.local`
Expected: all tests PASS.

- [ ] **Step 10: Commit**

```bash
git add -A
git commit -m "refactor: update cross-app myspace references to myproject/project"
```

---

### Task 7: Full test suite run and fix any remaining breakage

**Files:**
- Modify: any file surfaced by failures (expected to be none beyond Tasks 1–6, but this task exists to catch interaction effects)

**Interfaces:**
- Consumes: the full app, post-rename.
- Produces: a green test suite confirming the rename is behavior-preserving.

- [ ] **Step 1: Run the entire test suite**

Run: `docker compose exec app python manage.py test --settings pipes.settings.local`
Expected: all tests PASS. If any test fails on an import error or URL-reverse error naming `myspace`, fix the specific file and re-run just that test module.

- [ ] **Step 2: Run Django's full system check once more**

Run: `docker compose exec app python manage.py check --settings pipes.settings.local`
Expected: `System check identified no issues`.

- [ ] **Step 3: Commit (only if Step 1 required fixes)**

```bash
git add -A
git commit -m "fix: resolve remaining myspace references found by test suite"
```

(Skip this step entirely if Step 1 passed with no changes needed.)

---

### Task 8: Repo-wide grep sweep, documentation updates, and final verification

**Files:**
- Modify: `CLAUDE.md`
- Modify: `docs/claude/02-project-structures.md`
- Modify: `docs/ADRs/0003-user-authorization.md`
- Modify: `docs/ADRs/0004-domain-entity.md`
- Modify: `docs/ADRs/0005-config-intake.md`
- Modify: `docs/ADRs/0007-default-family.md`
- Modify: `docs/ADRs/0009-pipeline-viewer.md`
- Modify: `docs/ADRs/0010-project-run-viewer.md`
- Modify: `docs/ADRs/0011-family-context.md`
- Modify: `docs/ADRs/0012-catalog-design.md`
- Modify: `docs/ADRs/0015-update-impact-plan.md`
- Modify: `docs/ADRs/0017-ai-assistant.md`
- Modify: `docs/ADRs/0020-catalog-curator.md`
- Modify: `docs/ADRs/0026-catalog-config-inventory-merge.md`
- Modify: every file under `docs/superpowers/plans/*.md` and `docs/superpowers/specs/*.md` that references `myspace`/`MySpace`/`pipes.myspace` (per the earlier repo grep: ~45 files)

**Interfaces:**
- Consumes: the final renamed code from Tasks 1–7 as ground truth for what each doc reference should now say.
- Produces: no new code interfaces — documentation parity only.

- [ ] **Step 1: Re-run the repo-wide case-insensitive grep for `myspace`**

Run: `grep -rli myspace --include="*.py" --include="*.html" --include="*.json" --include="*.toml" --include="*.md" --include="*.txt" --include="*.css" --include="*.js" --include="*.jsx" . | grep -v node_modules`
Expected: only `docs/ADRs/*.md`, `docs/claude/*.md`, `CLAUDE.md`, and `docs/superpowers/plans|specs/*.md` files remain — zero remaining hits in `pipes/**/*.py`, `pipes/**/*.html`, `pipes/**/*.css`. If any non-doc file still appears, fix it and re-run this grep before continuing.

- [ ] **Step 2: Update `CLAUDE.md`**

In the project-structure tree: `myspace/` directory entry → `project/` with its description updated ("User personal dashboard..." stays, but file paths inside change). In §2's tree comments and anywhere else `myspace` appears, replace per context (module paths → `pipes.project`, URL/surface mentions → `myproject`).

- [ ] **Step 3: Update `docs/claude/02-project-structures.md`**

Update the `myspace` bullet under "Key domain apps" — rename section header reference to `project`, update all `pipes/myspace/...` paths to `pipes/project/...`, and all `myspace/...` URL-prefix / `myspace_*` url-name / `'myspace'` section-string mentions to `myproject` equivalents. Update the `assistant` bullet's `tools/myspace.py` references to `tools/project.py`.

- [ ] **Step 4: Update each listed ADR**

For each ADR file, replace every `myspace`/`MySpace` occurrence per its context: Python module paths (`pipes.myspace.views...`) → `pipes.project.views...`; URL paths/names/section strings (`/myspace/...`, `myspace_config_record_*`, `section == 'myspace'`) → `myproject` equivalents; prose/breadcrumb mentions ("MySpace dashboard", "MySpace / Projects") → "MyProject" equivalents. Update each touched ADR's `**Updated:**` date line to today's date per CLAUDE.md §5.

- [ ] **Step 5: Update the ADR table in `docs/claude/04-adrs-table.md` if any ADR's one-line gist mentions `myspace`**

Check each of the twelve ADR gists listed in the table for a `myspace` mention and update wording if present (none currently do, per the table's current content — confirm with a grep before skipping).

- [ ] **Step 6: Update historical plan/spec docs under `docs/superpowers/plans/` and `docs/superpowers/specs/`**

Per explicit user instruction, update `myspace`/`MySpace` references in these files too (overriding the general "ADRs describe current state, not history" norm, which doesn't apply to these plan/spec docs anyway). Apply the same contextual replacement rule as Step 4. Do not rename the files themselves (their filenames like `2026-06-09-catalog-myspace-separation.md` are historical identifiers, not code references — leave filenames as-is unless the user clarifies otherwise when reviewing).

- [ ] **Step 7: Final repo-wide grep confirms zero remaining `myspace` hits anywhere**

Run: `grep -rli myspace --include="*.py" --include="*.html" --include="*.json" --include="*.toml" --include="*.md" --include="*.txt" --include="*.css" --include="*.js" --include="*.jsx" . | grep -v node_modules`
Expected: empty output.

- [ ] **Step 8: Run the full test suite one last time**

Run: `docker compose exec app python manage.py test --settings pipes.settings.local`
Expected: all tests PASS.

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "docs: update CLAUDE.md, ADRs, and historical plans/specs for myspace->project/myproject rename"
```
