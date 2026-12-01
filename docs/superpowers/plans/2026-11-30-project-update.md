# Project Update (ADR 0030, step 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Actions → "Update Project" on `/project/<pk>/overview/` open a schema-driven edit form that runs the same validate → impact plan → apply logic as the pipeline panel.

**Architecture:** One shared module (`pipes/project/helpers/entity_update.py`) owns validation, impact planning and applying; `ImpactAnalyzeAPI`/`ImpactApplyAPI` become thin wrappers over it. A new kind-agnostic form builder (`entity_form.py`) and `EntityUpdateBaseView` implement a stateless edit → review → apply flow; `ProjectUpdateView` is the first (and only, in this plan) concrete kind.

**Tech Stack:** Django 5, DRF, Pydantic v2, Django templates + Bootstrap modal, plain JS for repeatable rows. Tests: Django `TestCase`.

**Spec:** `docs/superpowers/specs/2026-11-30-project-update-design.md` (design) and `docs/ADRs/0030-project-update-all.md` (ADR). Read both.

## Global Constraints

- Project code must not import from `pipes/catalog/`, `pipes/family/helpers/metadata_form.py`, `metadata_display.py` or `schema_introspection.py` (anti-goal: catalog and project stay separable). Annotation inspection is written fresh with `typing.get_origin/get_args`.
- Helper modules live in `pipes/project/helpers/` (CLAUDE.md §8). Views are one class per file in `pipes/project/views/` and exported from `views/__init__.py`.
- Permission: Editor (`min_level=3`) or superuser on the project `Entity`, via `pipes.access.utils.user_has_role_on_object`; anonymous → login redirect; Viewer/Contributor → `PermissionDenied`.
- Route/name: `project/<int:pk>/update/`, `project_update`. `EntityUpdateBaseView` + `ProjectUpdateView`; template `entity-update.html`; partial `partials/entity-form-field.html`; JS `pipes/project/static/js/entity-update.js`.
- `apply_update` stores the **raw proposed dict** (not a `model_dump`); syncs `Entity.name` when `metadata['name']` changed; one transaction. API statuses stay `400/403/404/409/422` with unchanged JSON.
- Validator for kind `project` is `ProjectValidator`; kinds not in the map keep today's legacy schema-only check, moved unchanged into the shared module.
- Impact rules unchanged (warnings only for projects). No migration.
- Stale-form message (exact format): `This {label} changed since you opened it. Reload and try again.` with `{label}` from `get_kind_label(entity.family, entity.kind)` lower-cased (Default project → `This project changed since you opened it. Reload and try again.`).
- UI: centered Bootstrap modal for Apply (never `confirm()`), square corners, no new rounded styles.
- Run tests with: `docker compose exec app python manage.py test <dotted.paths> --settings pipes.settings.local` (no other venv).
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

Inputs the spec implies but a happy-path test would miss; each has a test in the named task.

1. An **untouched submit** (optional keys absent or `null`, dates stored as `2024-01-01T00:00:00`, extra metadata keys not in the schema) must produce metadata equal to the stored one and an empty change list — Task 3, Task 4.
2. **Unparsable or blank input** (`scheduled_end='not-a-date'`, blank `name`, end before start) re-renders the form with the user's attempted values and error text, never a 500 and never a write — Task 3, Task 4.
3. **Stale form**: the metadata changes (e.g. via the pipeline panel) between page load and Review/Apply → refused, nothing written — Task 4.
4. **IFAC project** (`family='ifac'`): the form renders, and apply now validates instead of silently skipping — Task 2, Task 4.
5. **Markup in values** (`<script>` in a description) is escaped, and unknown stored keys survive a save — Task 3, Task 4.

---

### Task 1: Shared update module

**Files:**
- Create: `pipes/project/helpers/__init__.py` (empty), `pipes/project/helpers/entity_update.py`
- Test: `pipes/project/tests/test_entity_update.py`

**Interfaces:**
- Consumes: `pipes.domain.impact.ImpactAnalyzer` / `ImpactPlan`; `pipes.family.contrib.default.validators.ProjectValidator.ProjectValidator`.
- Produces (all in `entity_update.py`):
  - `VALIDATOR_MAP: dict[str, type[BaseValidator]] = {'project': ProjectValidator}`
  - `@dataclass ApplyResult(ok: bool, plan: ImpactPlan | None, errors: list[str], reason: str | None)` — `reason` is `None`, `'no_version'`, `'conflict'` or `'invalid'`.
  - `metadata_fingerprint(metadata: dict) -> str` — sha256 hex of `json.dumps(metadata, sort_keys=True, default=str, separators=(',', ':'))`.
  - `resolve_validator(entity) -> type[BaseValidator] | None` — `VALIDATOR_MAP.get(entity.kind)`.
  - `schema_class_for(entity) -> type[BaseModel] | None` — the mapped validator's `SCHEMA_CLASS`, else the legacy lookup (below).
  - `validate_metadata(entity, proposed: dict) -> list[str]`
  - `changed_keys(entity, proposed: dict) -> dict` — `{k: v}` for keys whose value differs from the current version's metadata.
  - `plan_changes(entity, changes: dict) -> ImpactPlan` — `ImpactAnalyzer(entity, changes).analyze()`.
  - `plan_update(entity, proposed: dict) -> ImpactPlan` — `plan_changes(entity, changed_keys(...))`.
  - `apply_update(entity, proposed: dict) -> ApplyResult`

- [ ] **Step 1: Write the failing tests** in `test_entity_update.py`. Helpers: `valid_project_meta(**over)` returns a full valid `ProjectSchema` dict (name, title, description, owner `{email, first_name, last_name}`, `scheduled_start='2026-01-01'`, `scheduled_end='2027-01-01'`, empty lists); `make_project(family='default', meta=None)` creates `Entity`+current `EntityVersion`; `ensure_family(name)` creates the `Family` row (`default` → `DefaultValidator`, `ifac` → `pipes.family.contrib.ifac.validators.IfacValidator`). Tests:
  - `test_resolve_validator_maps_project_only`: `resolve_validator(project) is ProjectValidator`; for a `model` entity it is `None`.
  - `test_validate_metadata_valid_returns_empty_list`.
  - `test_validate_metadata_end_before_start`: one error contains `'Scheduled start date must be before scheduled end date'`.
  - `test_validate_metadata_ifac_project_is_validated`: family `ifac`, `{'name': ''}` → non-empty errors (regression for the silent skip).
  - `test_validate_metadata_legacy_kind_uses_schema_only_check`: a `model` entity in family `default` with `{'name': ''}` → non-empty errors (legacy path); with no schema module for the family/kind → `[]`.
  - `test_plan_update_identical_metadata_has_no_changes`: `plan.change_summary == []`, `plan.impacts == []`, `plan.can_apply`.
  - `test_plan_update_shrinking_end_warns_for_downstream_run`: add a `project_run` entity (`scheduled_start='2026-02-01'`, `scheduled_end='2026-12-01'`) linked by `EntityRelationship(source=project, target=run, label='runs')`; proposed `scheduled_end='2026-06-01'` → one impact row with `kind == 'project_run'`, `impact == 'warning'`, `plan.can_apply is True`.
  - `test_apply_update_saves_metadata_and_syncs_name`: result `ok`, stored metadata equals the proposed dict exactly, `entity.name` equals the new `name`.
  - `test_apply_update_conflict_refuses_and_writes_nothing`: patch `pipes.project.helpers.entity_update.ImpactAnalyzer` to return `ImpactPlan(entity=e, can_apply=False)` → `reason == 'conflict'`, version metadata unchanged.
  - `test_apply_update_invalid_refuses`: `{'name': ''}` → `reason == 'invalid'`, `errors` non-empty, unchanged.
  - `test_apply_update_without_current_version`: version `is_current=False` → `reason == 'no_version'`.
  - `test_fingerprint_ignores_key_order_and_detects_change`.

- [ ] **Step 2: Run to verify failure**

Run: `docker compose exec app python manage.py test pipes.project.tests.test_entity_update --settings pipes.settings.local`
Expected: ERROR `ModuleNotFoundError: pipes.project.helpers`.

- [ ] **Step 3: Implement** `entity_update.py` with the signatures above. The legacy check (used by `validate_metadata` and `schema_class_for` for unmapped kinds) is `ImpactApplyAPI`'s current logic moved verbatim: import `pipes.family.contrib.<family>.schemas.<kind>`, find the attribute whose lowercase equals `kind.replace('_','')+'schema'`; `ImportError` → no schema (valid); constructing the class raising → one error string. `apply_update` order: no current version → `no_version`; `plan_update`; `not plan.can_apply` → `conflict` (plan attached); `validate_metadata` errors → `invalid`; then `transaction.atomic()` save `version.metadata = proposed` (`update_fields=['metadata']`) and the `Entity.name` sync.

- [ ] **Step 4: Run to verify pass** (same command). Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add pipes/project/helpers pipes/project/tests/test_entity_update.py
git commit -m "feat(project): shared entity_update module (validate, plan, apply)"
```

---

### Task 2: API endpoints delegate to the shared module

**Files:**
- Modify: `pipes/project/apis/ImpactAnalyzeAPI.py`, `pipes/project/apis/ImpactApplyAPI.py`
- Modify (test): `pipes/project/tests/test_impact_apis.py`

**Interfaces:**
- Consumes: `plan_changes`, `apply_update`, `ApplyResult` from Task 1.
- Produces: unchanged HTTP contract.

- [ ] **Step 1: Write the failing test** in `test_impact_apis.py`: `ImpactApplyAPITest.test_apply_returns_422_for_invalid_ifac_project` — create `Family` `ifac` (validator `IfacValidator`), an `ifac` project entity bound to the user as Editor, POST `{'metadata': {'name': ''}}` → 422 and `resp.json()['errors']` non-empty. Also change the existing 409 test's patch target from `pipes.project.apis.ImpactApplyAPI.ImpactAnalyzer` to `pipes.project.helpers.entity_update.ImpactAnalyzer` (the symbol moves; nothing else in the test changes).

- [ ] **Step 2: Run to verify failure**

Run: `docker compose exec app python manage.py test pipes.project.tests.test_impact_apis --settings pipes.settings.local`
Expected: the new IFAC test FAILS (200 instead of 422) and the 409 test FAILS (patch target missing in the unchanged API).

- [ ] **Step 3: Implement.** `ImpactAnalyzeAPI.post`: keep auth/permission/400 handling, replace the analyzer call with `plan_changes(entity, proposed_changes)` and return `plan.to_dict()`. `ImpactApplyAPI.post`: keep permission (403), no-current-version (404) and non-dict `metadata` (400) checks in the same order, then `result = apply_update(entity, proposed_metadata)`; `reason == 'conflict'` → 409 with `result.plan.to_dict()`; `'invalid'` → 422 `{'errors': result.errors}`; `'no_version'` → 404 `{'error': 'No current version found.'}`; ok → the existing success JSON (`entity_id`, `entity_name`, `metadata`). Remove the now-unused imports (`importlib`, `ImpactAnalyzer`).

- [ ] **Step 4: Run to verify pass**

Run: `docker compose exec app python manage.py test pipes.project.tests.test_impact_apis pipes.project.tests.test_entity_update pipes.domain.tests.test_impact pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local`
Expected: all PASS.

- [ ] **Step 5: Commit** (`refactor(project): impact APIs delegate to entity_update`).

---

### Task 3: Schema-driven form builder and reader

**Files:**
- Create: `pipes/project/helpers/entity_form.py`
- Create: `pipes/project/tests/form_helpers.py` (`post_from_fields`), `pipes/project/tests/test_entity_form.py`

**Interfaces:**
- Consumes: a Pydantic model class (e.g. `ProjectSchema`).
- Produces (in `entity_form.py`):
  - `ROW_INDEX_PLACEHOLDER = '__INDEX__'`
  - `@dataclass FormField(name: str, label: str, post_name: str, widget: str, value: Any, display: str, required: bool, help: str, children: list[FormField], rows: list[list[FormField]])`. `widget` ∈ `'text' | 'textarea' | 'number' | 'checkbox' | 'date' | 'group' | 'rows' | 'readonly'`. `children` = sub-fields of a `group`, or the blank template row of a `rows` field (post names contain `__INDEX__`); `rows` = existing rows, each a list of `FormField`.
  - `build_entity_form_fields(meta: dict, schema_class) -> list[FormField]` — schema field order; label is the field's `title` or its name; `help` is its `description`.
  - `read_entity_form_submission(meta: dict, schema_class, post) -> dict` — `post` is any mapping (`QueryDict` or `dict`).
- `form_helpers.post_from_fields(fields: list[FormField]) -> dict` (test-only): flattens descriptors into the POST dict the rendered form would submit (`checkbox` → `'on'` when truthy and omitted otherwise; `rows` → every existing row; `readonly` → omitted).

Widget rules: `str` → `text` (`textarea` when the field name is `description`); `int`/`float` → `number`; `bool` → `checkbox`; `datetime` → `date` (`display` = first 10 characters of the stored string); nested `BaseModel` → `group`; `list[BaseModel]` → `rows`; `Any` → `text` when the stored value is absent/`None`/`str`, else `readonly`; anything else (dict, list of scalars, unions) → `readonly`. Unwrap `Optional`/`X | None`.

Read rules: start from a copy of `meta` (unknown keys survive). Per schema field: `readonly` → keep the stored value untouched; key absent from `meta` and posted blank → leave absent; `None` stored and posted blank → keep `None`; `date` posted equal to the stored value's first 10 characters → keep the stored string, else the posted string; `number` → int/float coerced, a non-numeric string kept raw so the validator reports it; `checkbox` → presence; `group` → recurse into the stored sub-dict; `rows` → collect indices from keys matching `^<post_name>\.(\d+)\.`, order numerically, recurse each row against the stored row at that index (if any), drop rows whose posted values are all blank.

- [ ] **Step 1: Write the failing tests** in `test_entity_form.py` (use `ProjectSchema`; `sample_meta()` includes `owner`, one assumption, one requirement with `value='5'`, two milestones, `scheduled_start='2024-01-01T00:00:00'`, `scheduled_end='2024-12-31T00:00:00'`, and an extra key `'custom': {'a': 1}`):
  - `test_widget_types_for_project_schema`: `name`/`title` → `text`, `description` → `textarea`, `owner` → `group`, `milestones`/`assumptions`/`requirements` → `rows`, `scheduled_start` → `date` with `display == '2024-01-01'`.
  - `test_rows_blank_template_uses_index_placeholder`: `milestones` field's `children[0].post_name == 'milestones.__INDEX__.name'`; existing rows' first field is `milestones.0.name`.
  - `test_round_trip_is_identity`: `read(meta, S, post_from_fields(build(meta, S))) == meta` (covers extra key, date strings).
  - `test_round_trip_keeps_absent_and_null_optionals`: meta without `title`, `description`, lists, and with `owner.last_name=None` → result `== meta` (no keys added).
  - `test_changed_date_is_written_unchanged_date_is_not`: posting `'2024-02-01'` for `scheduled_start` → `'2024-02-01'`; posting `'2024-01-01'` → `'2024-01-01T00:00:00'`.
  - `test_nested_and_scalar_edits`: change `owner.email` and `description` → only those differ.
  - `test_rows_added_removed_and_blank_dropped`: POST milestone indices 0 and 2 (gap) plus an all-blank index 3 → two milestones, in index order; omitting index 1 removes it.
  - `test_non_string_any_value_is_readonly_and_preserved`: requirement `value=5` → widget `readonly`; round trip preserves int `5`.
  - `test_unparsable_values_are_kept_raw`: posting `scheduled_end='not-a-date'` → `'not-a-date'` stored in the result; with a local model having `count: int`, posting `'abc'` → `'abc'`.
  - `test_number_checkbox_and_unsupported_with_local_schema`: a local Pydantic model with `count: int`, `ratio: float | None`, `flag: bool`, `tags: list[str]`, `extra: dict` → widgets `number`, `number`, `checkbox`, `readonly`, `readonly`; unchecked checkbox posts nothing and reads back `False`.

- [ ] **Step 2: Run to verify failure**

Run: `docker compose exec app python manage.py test pipes.project.tests.test_entity_form --settings pipes.settings.local`
Expected: ERROR `ModuleNotFoundError: pipes.project.helpers.entity_form`.

- [ ] **Step 3: Implement** `entity_form.py` per the rules above. Build `post_name` by joining parent post name and field name with `.`, rows as `<post_name>.<index>`; the blank template row uses `__INDEX__` in place of the index. No cycle handling is needed for the project schema; guard recursion with a visited-class set that falls back to `readonly` on repeat.

- [ ] **Step 4: Run to verify pass** (same command). Expected: all PASS.

- [ ] **Step 5: Commit** (`feat(project): schema-driven entity form builder and reader`).

---

### Task 4: Update view, URL and templates (edit → review → apply)

**Files:**
- Create: `pipes/project/views/EntityUpdateBaseView.py`, `pipes/project/views/ProjectUpdateView.py`
- Create: `pipes/project/templates/entity-update.html`, `pipes/project/templates/partials/entity-form-field.html`
- Modify: `pipes/project/views/__init__.py` (export `ProjectUpdateView`), `pipes/project/urls.py` (route after `project_overview`)
- Test: `pipes/project/tests/test_project_update_view.py`

**Interfaces:**
- Consumes: Task 1 (`schema_class_for`, `validate_metadata`, `plan_update`, `apply_update`, `metadata_fingerprint`), Task 3 (`build_entity_form_fields`, `read_entity_form_submission`), `pipes.family.utils.get_kind_label`.
- Produces: `EntityUpdateBaseView(LoginRequiredMixin, View)` with class attribute `kind: str`, `template_name = 'entity-update.html'`, and overridable `get_entity(self, request, **kwargs) -> Entity`, `get_success_url(self, entity) -> str`, `get_cancel_url(self, entity) -> str`, `get_breadcrumbs(self, entity) -> list[tuple[str, str | None]]`. `ProjectUpdateView(EntityUpdateBaseView)` with `kind = 'project'` (entity by `kwargs['pk']`, success/cancel → `project_overview`).

**Behaviour** (state it in the code's tests, not prose):
- Every request: entity must exist, `entity.kind == self.kind`, have a current version (else `Http404`); `schema_class_for(entity)` must not be `None` (else `Http404`); superuser or `min_level=3` (else `PermissionDenied`).
- `GET` → mode `edit`, fields built from current metadata, hidden `fingerprint = metadata_fingerprint(current)`.
- `POST` requires `fingerprint` to equal the current fingerprint, else `messages.error(<stale message>)` and redirect to the same URL. Then by `action`:
  - `review`: proposed = `read_entity_form_submission(...)`; errors from `validate_metadata` → mode `edit`, fields rebuilt from the **proposed** dict, `errors` listed, status 200. No errors and `plan.change_summary == []` → mode `edit` with `messages.info('No changes to apply.')`. Otherwise mode `review`: context `plan` (`plan.to_dict()`), `can_apply`, hidden `proposed_json` (`json.dumps(proposed)`) and `fingerprint`; no editable fields are rendered in review mode.
  - `edit`: parse `proposed_json` → mode `edit` from that dict.
  - `apply`: parse `proposed_json` (bad JSON → mode `edit` with an error) then `apply_update`; ok → `messages.success(f'{label} "{name}" updated.')` and redirect to `get_success_url`; `conflict` → mode `review` with the plan; `invalid` → mode `edit` with errors; `no_version` → 404.
  - Unknown `action` → `HttpResponseBadRequest` (400).
- Template context also includes `entity`, `kind`, `cancel_url`, `breadcrumbs`, `errors`, `mode`. The template extends `base.html`, includes `project-left-sidebar.html`, renders the breadcrumbs in `sub_nav`, escapes all values (no `|safe`), shows errors in an alert, and in review mode shows a change-summary table (field, from, to) and an impacts table (entity, kind, field, current value, `warning`/`conflict` badge, message). **Apply** opens a centered Bootstrap modal whose confirm button submits `action=apply`; it is disabled when `can_apply` is false. **Back to edit** submits `action=edit`.

- [ ] **Step 1: Write the failing tests** in `test_project_update_view.py`. Setup: valid project (as in Task 1) with an Editor `User` bound via `UserResourceBinding`; `url = reverse('project_update', args=[pk])`; `form_post(extra)` = `post_from_fields(build_entity_form_fields(meta, ProjectSchema))` plus `fingerprint` and `action`. Tests:
  - `test_anonymous_redirects_to_login`; `test_viewer_and_contributor_get_403`; `test_editor_and_superuser_get_200`.
  - `test_non_project_entity_is_404`: a `project_run` pk on this URL.
  - `test_get_renders_every_schema_field`: `len(response.context['fields']) == len(ProjectSchema.model_fields)`; body contains `name="owner.email"`, `name="scheduled_start"`, `name="milestones.__INDEX__.name"`.
  - `test_review_with_no_changes_stays_in_edit_and_says_so`: mode `edit`, message `No changes to apply.` (Review Focus 1; also assert DB metadata unchanged).
  - `test_review_with_change_shows_summary_and_does_not_write`: change `description` → mode `review`, `plan['change_summary'][0]['field'] == 'description'`, `proposed_json` present, DB unchanged.
  - `test_review_shrinking_end_shows_downstream_warning_and_allows_apply`: run entity as in Task 1 → an impact row with `impact == 'warning'`, `can_apply` true.
  - `test_review_with_unparsable_date_rerenders_with_attempted_value`: `scheduled_end='not-a-date'` → status 200, mode `edit`, `errors` non-empty, body contains `not-a-date`, DB unchanged (Review Focus 2).
  - `test_review_blank_name_and_end_before_start_report_errors` (two assertions).
  - `test_apply_persists_syncs_name_and_redirects_to_overview`: follow `proposed_json` from a review response → 302 to `project_overview`, stored metadata equals proposed, `entity.name` updated, success message present.
  - `test_stale_fingerprint_is_refused_on_review_and_apply`: change stored metadata after loading the form → redirect to the same URL, error message `This project changed since you opened it. Reload and try again.`, DB unchanged (Review Focus 3).
  - `test_apply_refused_on_conflict`: patch `pipes.project.helpers.entity_update.ImpactAnalyzer` to `can_apply=False` → 200, mode `review`, DB unchanged.
  - `test_back_to_edit_keeps_attempted_values`: `action=edit` with `proposed_json` → mode `edit` and the changed description in the body.
  - `test_unknown_action_is_400`.
  - `test_ifac_project_form_renders_and_apply_validates`: family `ifac` project → GET 200; apply with `proposed_json` `{"name": ""}` → mode `edit`, errors non-empty (Review Focus 4).
  - `test_markup_is_escaped_and_unknown_keys_survive`: stored `description='<script>x</script>'` and `custom={'a': 1}` → GET body contains `&lt;script&gt;` and not `<script>x</script>`; after an unchanged-field edit + apply, `custom` is still `{'a': 1}` (Review Focus 5).

- [ ] **Step 2: Run to verify failure**

Run: `docker compose exec app python manage.py test pipes.project.tests.test_project_update_view --settings pipes.settings.local`
Expected: FAIL `NoReverseMatch: 'project_update'`.

- [ ] **Step 3: Implement** the views, route, `__init__` export and templates per the behaviour above. Follow `ProjectOverviewView`/`project-overview.html` for context, breadcrumbs (`MyProject` → project list → project → `Update`), container (`container-fluid px-4 my-4`) and modal markup conventions.

- [ ] **Step 4: Run to verify pass** (same command, plus `pipes.project.tests.test_project_overview_view`). Expected: all PASS.

- [ ] **Step 5: Commit** (`feat(project): project update view with review and apply`).

---

### Task 5: Repeatable rows (Add / Remove) in the form

**Files:**
- Create: `pipes/project/static/js/entity-update.js`
- Modify: `pipes/project/templates/entity-update.html`, `pipes/project/templates/partials/entity-form-field.html`
- Test: `pipes/project/tests/test_project_update_view.py`

**Interfaces:**
- Consumes: the `rows` field descriptor from Task 3 (`rows`, `children`, `ROW_INDEX_PLACEHOLDER`).
- Produces: markup contract — each `rows` field renders a container `data-rows="<post_name>"` holding its existing rows, a `<template data-row-template="<post_name>">` containing one blank row (post names with `__INDEX__`), an **Add row** button `data-add-row="<post_name>"`, and a **Remove** button `data-remove-row` per row. The script appends a clone of the template with `__INDEX__` replaced by `max(existing index) + 1` and removes a row's element on Remove; it is loaded from `{% block extra_scripts %}`.

- [ ] **Step 1: Write the failing test**: in a new `RowMarkupTest` class, `test_get_contains_row_template_and_script` — the body has, for `milestones`, a `<template data-row-template="milestones">` containing `milestones.__INDEX__.name`, an element with `data-add-row="milestones"`, one `data-remove-row` per existing milestone, and a `<script` tag whose `src` ends with `js/entity-update.js`.

- [ ] **Step 2: Run to verify failure** (`pipes.project.tests.test_project_update_view.RowMarkupTest`). Expected: FAIL (markup absent).

- [ ] **Step 3: Implement** the markup in the partial and the plain-JS behaviour (event delegation on `document`; no framework).

- [ ] **Step 4: Run to verify pass**, then verify in a browser: with the app running, open `/project/<pk>/update/` as an Editor; add a milestone row, remove another, click **Review changes**, confirm the summary lists the milestone change, then **Apply** via the modal. Expected: the overview shows the success message and the new milestone.

- [ ] **Step 5: Commit** (`feat(project): add/remove rows on the update form`).

---

### Task 6: Overview entry point

**Files:**
- Modify: `pipes/project/templates/project-overview.html:60-82` (Actions dropdown)
- Test: `pipes/project/tests/test_project_overview_view.py`

**Interfaces:**
- Consumes: `is_editor`, `is_admin` already in the overview context.

- [ ] **Step 1: Write the failing tests** in `ProjectOverviewViewTest`-style classes: `test_editor_sees_enabled_update_link` — Editor user: body contains `href="/project/<pk>/update/"` and not `coming soon`; `test_editor_does_not_see_delete`: the Actions menu of an Editor (level 3) has no Delete item and no `deleteProjectModal` trigger; `test_viewer_and_contributor_see_no_actions_menu_update_link`; `test_admin_sees_update_and_delete`.

- [ ] **Step 2: Run to verify failure** (`pipes.project.tests.test_project_overview_view`). Expected: FAIL (placeholder still rendered, no link).

- [ ] **Step 3: Implement**: change the Actions dropdown guard from `{% if is_admin %}` to `{% if is_editor %}`; replace the disabled placeholder with `<a class="dropdown-item py-1" href="{% url 'project_update' entity.pk %}">` using the same icon and label `Update {{ kind_labels_singular.project|default:"Project" }}`; keep the Danger Zone header and Delete item inside `{% if is_admin %}`; keep the delete modal include gated as it is today.

- [ ] **Step 4: Run to verify pass** (overview + update view tests). Expected: all PASS.

- [ ] **Step 5: Commit** (`feat(project): enable Update on the project overview`).

---

### Task 7: Documentation and full verification

**Files:**
- Modify: `docs/ADRs/0030-project-update-all.md` (Status → `Accepted`; add the sentence "Enabled kinds: `project`." under §1; the review step carries the reviewed metadata as hidden `proposed_json`, and a no-change review stays on the edit page — add to §4)
- Modify: `docs/ADRs/0015-update-impact-plan.md` (Updated date; state that `ImpactAnalyzeAPI`/`ImpactApplyAPI` delegate to `pipes/project/helpers/entity_update.py`; no change-history wording)
- Modify: `CLAUDE.md` (project tree: `project/helpers/`, `ProjectUpdateView`/`EntityUpdateBaseView`, `entity-update.html`, `static/js/`), `docs/claude/02-project-modules.md` (`project` entry: update flow, permission, validator map)
- Modify: `docs/claude/04-adrs-table.md` only if the ADR title changes (it does not)

- [ ] **Step 1: Update the docs** above, stating current facts only.
- [ ] **Step 2: Run the project, family, domain and config suites**

Run: `docker compose exec app python manage.py test pipes.project pipes.domain pipes.family pipes.config --settings pipes.settings.local`
Expected: all PASS, no new failures against `develop`.

- [ ] **Step 3: Commit** (`docs: ADR 0030 accepted; project update documented`).

---

## Self-review notes

- Spec coverage: shared module (Task 1), API wrappers incl. IFAC regression (2), field builder/reader incl. round-trip and date handling (3), view/flow/fingerprint/permissions (4), repeatable rows (5), overview entry and Editor gating (6), ADR/CLAUDE.md/ADR 0015 docs (7). Spec statement "existing `test_impact_apis.py` keeps passing unchanged" is refined: only the `ImpactAnalyzer` patch target in one test moves with the symbol (Task 2).
- Plan calls beyond the spec (flag at handoff): review mode carries `proposed_json` instead of re-rendering fields; no-change review stays on the edit page with an info message; unknown schema/`Any` shapes render read-only; annotation inspection is written fresh rather than reusing `pipes/family/helpers/schema_introspection.py`.
