# Project Team Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users create, edit and delete a project's teams from the UI (teams list "+ New Team", team detail Actions dropdown with a confirmation modal that blocks deleting a team that still has members) and manage a team node in the pipeline panel like project and project run nodes.

**Architecture:** `team` joins the shared update machinery (ADR 0030/0031): `VALIDATOR_MAP`, a team-name rule, a team impact policy, an update page with embed mode. A small generic `EntityCreateBaseView` (domain) creates entities under a parent; teams get their own delete view that removes only the team and its relationships. The pipeline viewer serves team nodes through the existing descriptor API and drawer.

**Tech Stack:** Django 5, Pydantic v2, Django templates + Bootstrap modals, React/Webpack (committed production bundles).

**Spec:** `docs/superpowers/specs/2026-11-30-project-team-management-design.md` (read it first). Related ADRs: 0030, 0031.

## Global Constraints

- Relationship labels: `project -[_contains]-> team`, `team -[affiliated]-> model`. Never use `downstream()` to decide what a team delete removes: team delete removes the team, every `EntityRelationship` where it is source or target, and nothing else (affiliated models, runs and datasets survive).
- Delete is **blocked while the team's current metadata has any members**: the modal shows "Remove all members before deleting the team attached to the project." with no delete button, and the server refuses a direct POST with the same message (error message + redirect to the team detail page, nothing changed).
- Permissions: create and edit need Editor (level 3) via `user_can_update(user, parent_or_entity, 3)`; delete needs Admin (level 5) on the project (superuser passes). Viewers/Contributors see no "+ New Team", Edit or Delete.
- Team name rule: unique within the project, compared trimmed and case-insensitive; on an update it applies only when the trimmed, lower-cased name differs from the current one; stored names are trimmed (`Entity.name` and `metadata['name']`); name length maximum applies on create too.
- Creating a team links only the project (`_contains`); it never adds `affiliated` edges. Renaming a team never edits models; the review shows a warning row per affiliated model whose `modeling_team` equals the old name.
- Domain code must not import `pipes.project` or `pipes.catalog`; project code must not import `pipes.catalog`. Helpers in `helpers/`; one view class per file; confirmations are centered Bootstrap modals; square corners; user text auto-escaped.
- Top-level `_` keys are never persisted (existing `strip_ui_keys`); apply stores the proposed dict as read (plus the team name trim).
- Bundles under `static/bundles/` are prebuilt and committed: only Task 6 rebuilds them (`docker compose exec webpack npm run build`, commit ONLY `projectPipeline.js` and `projectRunPipeline.js`, `git checkout -- static/bundles/reactflow.js`); every other task must never `git add` anything under `static/bundles/` (the watch container rewrites them).
- Backend tests: `docker compose exec app python manage.py test <dotted.paths> --settings pipes.settings.local`; JS tests: `docker compose exec webpack npm test`.
- Known pre-existing failures (identical on baseline, unrelated): `test_overview_admin_gets_descendants_by_kind`; `pipes.config` tests `test_save_with_valid_content_sets_validated_status`, `test_submit_creates_project_entity_and_redirects`, `test_explicit_binding_surfaces_record`; Cognito tests in `pipes.accounts`; `pipes.assistant` consumer/tools tests.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; commit only the task's files with explicit `git add`.

## Review Focus

1. **Delete never cascades**: affiliated models (and their runs/datasets) survive a team delete; only the team, its relationships and its M2M rows go — Task 5.
2. **Members block is server-side and escapable**: a POST with members present changes nothing and shows the message; a team with members can be emptied through the update form (blank rows ignored, `members` stored as `[]`) so the block cannot trap the user — Tasks 3 and 5.
3. **Name rule precision**: duplicates blocked case-insensitively on create and on rename, trimmed names stored, an unchanged name stays editable even if the project already has duplicate names, same rule through the drawer/impact APIs — Tasks 2, 3, 4.
4. **Access**: a team of another project is 404 on every team URL; Viewers/Contributors cannot create/edit/delete by direct URL and do not see the buttons; Admin-only delete — Tasks 3-5.
5. **Pipeline team node end to end**, including a team under an IFAC-family project — Task 6.

---

### Task 1: ADR 0032 (before any code)

**Files:** Create `docs/ADRs/0032-project-team-management.md`; modify `docs/claude/04-adrs-table.md`.

- [ ] **Step 1:** Write ADR 0032 in the format of ADR 0030/0031 (Date 2026-11-30, Status `Proposed`; Context, Decision, Alternatives Considered, Consequences, Related 0003, 0007, 0030, 0031). Content from the spec: pages and routes (`project_team_create`, `project_team_update`, `project_team_delete`), create flow, delete rules (members block, modal variants, relationship-only removal), name rule and trimming, `TeamUpdatePolicy` rename warning, no auto-linking on create, permissions, pipeline team node. Current-system wording (no was/now/previously/replaces).
- [ ] **Step 2:** Add the table row after 0031: `| 0032 | docs/ADRs/0032-project-team-management.md | Project team management — create, update, delete (blocked while members exist), team name rule, pipeline team node |`.
- [ ] **Step 3: Commit** (`docs: ADR 0032 project team management`).

---

### Task 2: Shared foundations — team in the update machinery, name rule, impact policy

**Files:**
- Create: `pipes/domain/helpers/team_rules.py`, `pipes/family/contrib/default/policies/TeamUpdatePolicy.py`
- Modify: `pipes/domain/helpers/entity_update.py`, `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py`
- Test: `pipes/domain/tests/test_team_rules.py` (new), `pipes/domain/tests/test_entity_update.py`, `pipes/family/contrib/default/tests/test_policies.py` (follow its existing style), `pipes/domain/tests/test_entity_form.py`

**Interfaces:**
- `team_rules.py`: `normalise_team_metadata(metadata: dict) -> dict` (copy with `name` stripped when it is a string); `team_name_errors(projects: list[Entity], entity: Entity | None, proposed: dict) -> list[str]` — empty/whitespace name -> one error; when `entity` is given and the trimmed lower-cased proposed name equals the trimmed lower-cased current name (`entity.current_version.metadata['name']`, else `entity.name`) -> `[]`; otherwise for each project, every OTHER team (`downstream(project).filter(kind='team')` excluding `entity`) whose current-metadata name (fallback `Entity.name`) matches trimmed/lower-cased -> `["A team named '<name>' already exists in this project."]`; `team_has_members(metadata: dict) -> bool` (`members` is a non-empty list).
- `entity_update.py`: `VALIDATOR_MAP['team'] = TeamValidator`; `EXTRA_VALIDATORS: dict[str, Callable[[list[Entity], Entity | None, dict], list[str]]] = {'team': team_name_errors}`; `NORMALISERS: dict[str, Callable[[dict], dict]] = {'team': normalise_team_metadata}`; `normalise_metadata(kind: str, metadata: dict) -> dict` (applies the kind's normaliser, identity otherwise); `validate_metadata(entity, proposed)` additionally runs the kind's extra validator with `owning_projects(entity)` and `entity`; `plan_update`, `plan_changes` and `apply_update` apply `strip_ui_keys` then `normalise_metadata` first (so the stored name is trimmed); new `validate_new_metadata(kind: str, parent: Entity, proposed: dict) -> tuple[dict, list[str]]` for creation: strips UI keys, normalises, runs `VALIDATOR_MAP[kind]` schema validation, the name-length check and the kind's extra validator with `([parent], None, normalised)`; returns `(normalised, errors)`; raises `KeyError`-free `ValueError` for a kind not in `VALIDATOR_MAP`.
- `TeamUpdatePolicy(BaseUpdatePolicy).check_as_upstream(entity, proposed, child, child_metadata)`: for a `child` of kind `model` whose `child_metadata['modeling_team']` equals the entity's CURRENT name while the trimmed proposed name differs, return one `ImpactRow(entity_id=child.pk, entity_name=child.name, kind='model', direction='downstream', field='modeling_team', current_value=<old name>, impact='warning', message=...)`; never `conflict`. Registered as `'team': TeamUpdatePolicy` in `KIND_POLICY_MAP`.

- [ ] **Step 1: Write failing tests.**
  - `test_team_rules.py`: `normalise_team_metadata` trims; `team_name_errors` — blank name error; duplicate on create (`entity=None`) case-insensitively and with surrounding spaces; no error for a unique name; rename to another existing team's name errors; rename that only changes the case of its own name to a unique value passes; unchanged name passes even when another team already has a case-variant duplicate (existing duplicates stay editable); a team in a DIFFERENT project with the same name does not collide; `team_has_members` for `[]`, missing, `None`, non-empty.
  - `test_entity_update.py`: `supports_update(team)` true; `validate_metadata` for a team returns the schema errors (`{'name': 'x', 'members': [{'email': 'bad'}]}`) and the duplicate-name error; `apply_update` on a team stores the trimmed name and syncs `Entity.name`; `validate_new_metadata('team', project, {...})` returns the normalised dict and `[]` for valid input, errors for duplicate / bad email / name over 255 chars, and raises `ValueError` for kind `model`; `plan_update` on a team whose only difference is surrounding whitespace in the name reports no change.
  - `test_policies.py`: renaming a team warns once per affiliated `model` whose `modeling_team` equals the old name (impact `warning`, `can_apply` stays true), not for a model naming another team, not when the name is unchanged, not for non-model descendants; use `ImpactAnalyzer` the way the existing policy tests do.
  - `test_entity_form.py`: `TeamSchema` fields classify as `name`: text, `description`: text/textarea, `members`: rows with sub-fields email/first_name/last_name/organization; untouched round trip of a team with members is identity; a POST that drops all member rows (or only blank ones) yields `members == []` (not missing, not the old list) when the stored value was a non-empty list.
- [ ] **Step 2: Run to verify failure** — `docker compose exec app python manage.py test pipes.domain.tests.test_team_rules pipes.domain.tests.test_entity_update pipes.domain.tests.test_entity_form pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local`.
- [ ] **Step 3: Implement** the interfaces. If the members-emptying test fails with the existing reader (stored list + all rows removed), fix the reader in `pipes/domain/helpers/entity_form.py` minimally so a removed/blank row set over a stored non-empty list yields `[]`, and add that to the report.
- [ ] **Step 4: Run to verify pass** — the four modules plus `pipes.domain pipes.project pipes.family` (known failures only).
- [ ] **Step 5: Commit** (`feat(domain): team in the update machinery, team name rule and rename impact policy`).

---

### Task 3: Team update page

**Files:**
- Create: `pipes/project/views/ProjectTeamUpdateView.py`
- Modify: `pipes/project/views/__init__.py`, `pipes/project/urls.py`, `pipes/project/templates/project-left-sidebar.html` (Teams highlight for the new url names)
- Test: `pipes/project/tests/test_project_team_update_view.py` (new)

**Interfaces:** `ProjectTeamUpdateView(EntityUpdateBaseView)`: `kind = 'team'`, `template_name = 'entity-update.html'`, `embed_template_name = 'entity-update-embed.html'`; route `project/<int:project_pk>/teams/<int:team_pk>/update/`, name `project_team_update`; `get_entity` loads the project (`kind='project'`, 404) then `downstream(project).filter(kind='team')` by `team_pk` (404); `get_sidebar_entity` returns the project; success and cancel -> `project_team_detail` (`[project.pk, team.pk]`); breadcrumbs MyProject > project plural > `<project label>[pk]` (`project_overview`) > team plural (`project_team_list`) > `<team label>[pk]` (`project_team_detail`) > Update. Mirror `ProjectRunUpdateView`.

- [ ] **Step 1: Write failing tests** (fixtures: project with an Editor/Viewer/Contributor bound on the PROJECT; teams linked by `EntityRelationship(source=project, target=team, label='_contains')`; a model linked `team -[affiliated]-> model`): anonymous redirect; Viewer/Contributor 403; Editor 200; superuser 200; wrong project pk or non-team pk 404; team of another project 404; GET renders `name`, `description`, `members.0.email`, a blank template row with `members.__INDEX__.email`; untouched review says "No changes to apply."; edit description + add a member -> review shows the change, apply stores exactly and redirects to the team detail, `updated_by` set; rename to an existing team's name (and a case variant) -> errors re-render with attempted values and nothing written; rename to a unique name with surrounding spaces stores the trimmed name and syncs `Entity.name`; unchanged name edit works while the project holds two duplicate-case teams; rename shows one warning row per affiliated model whose `modeling_team` matches and apply still succeeds; removing all members through the form stores `members == []`; invalid member email shows an error and writes nothing; stale fingerprint refused; embed variant (`?embed=1`) renders without chrome with `X-Frame-Options: SAMEORIGIN` and its apply returns the done page (one test per behaviour, small); IFAC-family project team.
- [ ] **Step 2: Run to verify failure** (`pipes.project.tests.test_project_team_update_view`).
- [ ] **Step 3: Implement** view, export, route, sidebar highlight.
- [ ] **Step 4: Run to verify pass** (this module + `pipes.project.tests.test_project_update_view pipes.project.tests.test_project_run_update_view`).
- [ ] **Step 5: Commit** (`feat(project): team update page`).

---

### Task 4: Team create page and "+ New Team"

**Files:**
- Create: `pipes/domain/views/EntityCreateBaseView.py`, `pipes/domain/helpers/entity_create.py`, `pipes/project/views/ProjectTeamCreateView.py`, `pipes/project/templates/entity-create.html`
- Modify: `pipes/project/views/__init__.py`, `pipes/project/urls.py`, `pipes/project/views/ProjectTeamListView.py`, `pipes/project/templates/project-team-list.html`, `pipes/project/templates/project-left-sidebar.html`
- Test: `pipes/domain/tests/test_entity_create.py` (new), `pipes/project/tests/test_project_team_create_view.py` (new), `pipes/project/tests/test_project_team_list_view.py`

**Interfaces:**
- `entity_create.py`: `create_entity_from_metadata(kind: str, parent: Entity, parent_label: str, metadata: dict, user) -> Entity` — one `transaction.atomic()`: `Entity(family=parent.family, kind=kind, name=metadata['name'], created_by=user)`, `EntityVersion(entity, version=1, schema_version='v1', metadata=metadata, is_current=True, created_by=user, updated_by=user)`, `EntityRelationship(source=parent, target=entity, label=parent_label, created_by=user)`; returns the entity.
- `EntityCreateBaseView(LoginRequiredMixin, View)`: class attributes `kind: str = ''`, `template_name: str | None = None`, `parent_label: str = ''`; overridable `get_parent(self, request, **kwargs) -> Entity`, `get_success_url(self, entity) -> str`, `get_cancel_url(self, parent) -> str`, `get_breadcrumbs(self, parent) -> list[tuple[str, str | None]]`, `get_sidebar_entity(self, parent) -> Entity` (default `parent`). `dispatch`: unauthenticated -> `handle_no_permission()`; `ImproperlyConfigured` when `template_name`, `parent_label` or `kind` unset or `kind not in VALIDATOR_MAP`; parent via `get_parent`; `PermissionDenied` unless superuser or `user_can_update(user, parent, min_level=3)`; `self.schema_class = VALIDATOR_MAP[kind].SCHEMA_CLASS`; `self.label = get_kind_label(parent.family, kind)`. `get` renders the blank form (`build_entity_form_fields({}, schema_class)`); `post` (any `action`) reads `read_entity_form_submission({}, schema_class, POST)`, calls `validate_new_metadata(kind, parent, proposed)`; errors -> re-render (200) with fields rebuilt from the proposed dict and the error list; success -> `create_entity_from_metadata`, `messages.success(f'{label} "{name}" created.')`, redirect to `get_success_url`. Context: `entity` (= sidebar entity, for the project sidebar), `parent`, `kind`, `label`, `fields`, `errors`, `cancel_url`, `breadcrumbs`.
- `ProjectTeamCreateView(EntityCreateBaseView)`: `kind='team'`, `template_name='entity-create.html'`, `parent_label='_contains'`; route `project/<int:pk>/teams/new/`, name `project_team_create` (declare it BEFORE the `teams/<int:team_pk>/` routes if ordering matters); `get_parent` = project by `pk` (`kind='project'`, 404); success -> `project_team_detail`; cancel -> `project_team_list`; breadcrumbs MyProject > projects > project[pk] > teams > "New <team label>".
- `entity-create.html`: extends `base.html`, project left sidebar (`{% include "project-left-sidebar.html" with entity=entity %}`), breadcrumbs from the context, heading "New <label>", error alert like the update page, one POST form with `{% csrf_token %}`, the fields via `partials/entity-form-field.html` in a card, Cancel link and a blue Create button (`name="action" value="create"`), load `js/entity-update.js` (rows Add/Remove) in `extra_scripts`.
- Team list: `ProjectTeamListView` passes `is_editor` (superuser or role >= 3 on the project); `project-team-list.html` shows a blue "+ {{ kind_labels_singular.team|default:'Team' }}" … rendered as "+ New Team" (label from `kind_labels_singular.team|default:"Team"`, text `New <label>`) button linking to `project_team_create` in the header when `is_editor`; the sidebar highlights Teams for `project_team_create`.

- [ ] **Step 1: Write failing tests.** `test_entity_create.py`: `create_entity_from_metadata` creates entity, version 1 current (`created_by`/`updated_by`), `_contains` relationship project->team, family from parent, name from metadata; atomicity (a failing relationship create rolls back the entity — patch `EntityRelationship.objects.create` to raise); base view `ImproperlyConfigured` for an unmapped kind (small subclass in the test). `test_project_team_create_view.py`: anonymous redirect; Viewer/Contributor 403; Editor 200; superuser 200; non-project pk 404; GET renders `name`, `description`, `members.__INDEX__.email` blank row and a Create button; valid POST creates the team (assert Entity kind/family/name, version metadata equals the proposed dict, `_contains` link, NO `affiliated` links even when a model's `modeling_team` equals the name), redirects to `project_team_detail`, success message; name with surrounding spaces stored trimmed; duplicate name (exact, case variant, spaces) re-renders with the error and attempted values, nothing created; blank name error; invalid member email error keeps attempted member row; blank member rows ignored; name over 255 characters error; `_entity_pk` posted is dropped; created team appears in the teams list and in `downstream(project)`; IFAC project. `test_project_team_list_view.py`: "+ New" button present for Editor with the create URL, absent for Viewer/Contributor.
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement** helper, base view, team view, template, route, list changes.
- [ ] **Step 4: Run to verify pass** (the new modules + `pipes.project pipes.domain`; known failures only).
- [ ] **Step 5: Commit** (`feat(project): create a team from the teams list`).

---

### Task 5: Team delete and the detail page Actions dropdown

**Files:**
- Create: `pipes/project/views/ProjectTeamDeleteView.py`
- Modify: `pipes/project/views/__init__.py`, `pipes/project/urls.py`, `pipes/project/views/ProjectTeamDetailView.py`, `pipes/project/templates/project-team-detail.html`
- Test: `pipes/project/tests/test_project_team_delete_view.py` (new), `pipes/project/tests/test_project_team_detail_view.py` (new or extend existing)

**Interfaces:**
- `ProjectTeamDeleteView(LoginRequiredMixin, View)`, POST only (GET -> 405), route `project/<int:project_pk>/teams/<int:team_pk>/delete/`, name `project_team_delete`. Project by `project_pk` (`kind='project'`, 404); `PermissionDenied` unless superuser or `user_has_role_on_object(user, project, min_level=5)`; team = `downstream(project).filter(kind='team')` by `team_pk` (404). If `team_has_members(team.current_version.metadata)`: no change, `messages.error(request, 'Remove all members before deleting the team attached to the project.')`, redirect to `project_team_detail`. Else in `transaction.atomic()`: `EntityRelationship.objects.filter(Q(source=team) | Q(target=team)).delete()` then `team.delete()`; `messages.success(request, f'Team "<name>" deleted.')` (name from metadata, label via `get_kind_label`); redirect to `project_team_list`. Nothing else is touched.
- `ProjectTeamDetailView` context adds `is_editor` (role >= 3 on the project), `is_admin` (role >= 5), `has_members` (`team_has_members`), `member_count`; `project-team-detail.html` header (beside the title block) gets an **Actions** dropdown shown when `is_editor`: a "Team" section with `Edit <team label>` -> `project_team_update`; when `is_admin` a "Danger Zone" section with `Delete <team label>` opening `#deleteTeamModal`. The centered modal: when `has_members`, body text "Remove all members before deleting the team attached to the project." and only a Close button (no `<form>`, no delete button); otherwise it names the team, lists the affiliated models (`affiliated_models`, each name; or "No affiliated models.") with the note that they keep their team name but lose the link to the team, and has Cancel plus a form `method="post"` to `project_team_delete` with `{% csrf_token %}` and a red Delete submit button. The modal markup is rendered only for `is_admin`.

- [ ] **Step 1: Write failing tests.**
  - Delete view: anonymous redirect; Viewer/Contributor/Editor (project-bound, level < 5) 403 and nothing deleted; Admin and superuser can delete a member-less team: team entity gone, its `_contains` and `affiliated` relationships gone, **affiliated model entity still exists with its own relationships to its run intact**, project and sibling teams untouched, success message, redirect to the list; team whose metadata has members -> nothing deleted, error message text exactly "Remove all members before deleting the team attached to the project.", redirect to the team detail; `members: []`, missing `members`, and `members: None` count as no members; wrong project / non-team pk / other project's team -> 404; GET -> 405; a `ConfigRecord` linked to the team via `entities` survives while the team is removed from `config_record.entities`.
  - Detail page: Editor sees the Actions dropdown with `href` to `project_team_update` and no Delete/`deleteTeamModal`; Admin sees Delete and the modal; Viewer/Contributor see no Actions; with members the modal contains the exact blocking sentence, `data-bs-dismiss`, and NO `<form` posting to `project_team_delete` and no `btn-danger` Delete button; without members the modal contains the delete form (action URL, csrf token), lists affiliated model names (and "No affiliated models." when none).
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement** view, route, detail view context and template.
- [ ] **Step 4: Run to verify pass** (new modules + `pipes.project`).
- [ ] **Step 5: Commit** (`feat(project): delete a team from its detail page (blocked while it has members)`).

---

### Task 6: Pipeline team node and bundles

**Files:**
- Modify: `reactflow/src/common/AttributePanel.jsx` (`FIELDS_KINDS` gains `'team'`), `pipes/project/templates/project-pipeline.html` (`updateUrls.team`), `reactflow/tests/panelLogic.test.js` (add a `team` node case)
- Modify (committed artefacts, last): `static/bundles/projectPipeline.js`, `static/bundles/projectRunPipeline.js`
- Test: `pipes/project/tests/test_pipeline_templates.py`, `pipes/domain/tests/test_entity_fields_api.py`

**Interfaces:** `updateUrls` in `project-pipeline.html` becomes `{project, project_run, team}` where `team` is `{% url 'project_team_update' entity.pk 987654321 as team_update_url %}` with `.replace("987654321", "__pk__")` (same technique as `project_run`); `updateUrlForNode` already fills `__pk__` for any kind in the map.

- [ ] **Step 1: Write failing tests.** Django: the project pipeline page (Editor) contains the `project_team_update` URL pattern with the placeholder inside `updateUrls.team`; `EntityFieldsAPI` serves a team: project-level Viewer 200 with `can_edit` false and `fields` containing `name`, `description` and a `members` rows field with the member rows' sub-fields, project-level Editor `can_edit` true, a team of an IFAC-family project 200; JS: `updateUrlForNode({id: '145', type: 'team', data: {}}, {team: '/project/1/teams/__pk__/update/'})` returns `/project/1/teams/145/update/`.
- [ ] **Step 2: Run to verify failure** (`pipes.project.tests.test_pipeline_templates pipes.domain.tests.test_entity_fields_api`, `docker compose exec webpack npm test`).
- [ ] **Step 3: Implement** the three edits.
- [ ] **Step 4: Verify** the Django and JS tests, `docker compose logs webpack --tail 30` (compiled successfully), then LAST rebuild the production bundles (`docker compose exec webpack npm run build`), `git checkout -- static/bundles/reactflow.js`, confirm both committed bundles are the ~1.9MB production builds (0 `eval(`) and that `git status` shows only those two bundle files changed. Write the browser checklist (open a team node in `/project/<pk>/pipeline/`: structured view with a Members table; Edit opens the drawer with the team form; add a member row, Review, Apply -> panel and node update; Viewer sees no Edit) into the report.
- [ ] **Step 5: Commit** in two commits: source + tests (`feat(reactflow): team node uses the structured view and edit drawer`), bundles (`build: rebuild pipeline viewer bundles`).

---

### Task 7: Docs and full verification

**Files:** Modify `docs/ADRs/0032-project-team-management.md` (Status `Accepted`, final facts), `docs/ADRs/0030-project-update-all.md` (enabled kinds: project, project_run, team; the extra-validator and normaliser maps), `docs/ADRs/0031-pipeline-panel-embedded-update.md` (served kinds include team), `docs/ADRs/0003-user-authorization.md` (permission table: create/edit team Editor 3, delete team Admin 5), `docs/ADRs/0007-default-family.md` (team list/detail pages), `docs/claude/02-project-modules.md`, `CLAUDE.md` (tree: `EntityCreateBaseView`, `entity_create.py`, `team_rules.py`, `TeamUpdatePolicy`, new views/templates).

- [ ] **Step 1: Update the docs** as current-system facts (no change-history words); update each ADR's `**Updated:**` line.
- [ ] **Step 2: Full verification** (record outputs): `docker compose exec app python manage.py test pipes.domain pipes.project pipes.family --settings pipes.settings.local` (known failure only), `manage.py check`, `docker compose exec webpack npm test`, `git status` clean.
- [ ] **Step 3: Commit** (`docs: ADR 0032 accepted; project team management documented`).

---

## Self-review notes

- Spec coverage: team in shared machinery + name rule + normaliser + policy (Task 2); update page (3); create + "+ New Team" + generic create base (4); delete + detail Actions + blocking modal (5); pipeline team node + bundles (6); ADR + docs (1, 7). Spec's "per-kind extra validator map" is `EXTRA_VALIDATORS`/`NORMALISERS` in `entity_update.py` backed by `team_rules.py`.
- Calls beyond the spec: `team_has_members` lives in `team_rules.py` (shared by the delete view and the detail page); create sets `updated_by` on the first version; the create form allows any POST `action` value; the Record Log of the detail page is out of scope.
