# Project Team Management — Design

## Intent & why

A project's teams can only come from a config upload today. The team pages are read-only:
`/project/<pk>/teams/` lists them and `/project/<pk>/teams/<team_pk>/` shows one. A team's attributes cannot be created,
edited or removed in the UI, and the team node in the pipeline panel (`/project/<pk>/pipeline/`) still uses the old
inline editor, with the same unreadable lists of objects the project and project run nodes had (here: `members`).

The user wants teams managed like the other project entities: create from the list page, edit and delete from the
detail page, and the pipeline team node shown and edited with the structured view and drawer (ADR 0030, ADR 0031).

## Goals

- **Create:** a "+ New Team" button on the teams list page (Editors and above) opens a create page built from `TeamSchema`
  (name, description, members rows with email / first name / last name / organization), validated, then creates the team
  in the project and opens its detail page.
- **Update:** an update page for a team (same edit → Review → Apply flow, same impact review, same embed mode as the
  project and project run update pages).
- **Delete:** a team detail page **Actions** dropdown with **Edit** (Editors and above) and **Delete** (Admin only).
  Delete always asks for confirmation in a centered modal.
  - **Blocked while the team has members.** The modal then explains "Remove all members before deleting the team
    attached to the project." and offers no delete button; the server refuses a direct POST the same way. A team with no
    members can be deleted after the confirmation.
- **Pipeline:** the team node's panel shows the structured view and Edit opens the update page in the drawer, like the
  project and project run nodes.

## Non-goals

- No per-team access control, and no moving a team between projects.
- No change to config intake (teams still arrive from a config upload; "From Config" for teams is not added here).
- No rewriting of model metadata when a team is renamed (the review warns instead).
- No team update from the run pipeline page (it has no team nodes).

## Anti-goals

- Deleting a team must never delete anything but the team and its own relationships. The generic cascade
  (`downstream(entity)`) follows every relationship, including `affiliated` to models, so it must not be used here.
- No second copy of validation, impact or apply logic: teams plug into the existing shared modules.

## Constraints & findings

- Relationships: `project -[_contains]-> team` and `team -[affiliated]-> model`. `upstream(team)` therefore includes the
  project and the project is the owning project for access (`user_can_update` via `owning_projects`).
  `PipelineLoadAPI` hides `_`-labelled edges, so the pipeline shows team nodes and their `affiliated` edges.
- `downstream(project)` includes teams (through `_contains`), which is how `ProjectTeamListView` /
  `ProjectTeamDetailView` find them.
- Models carry the team name as a string (`ModelSchema.modeling_team`); intake links a model to a team by exact name.
- `TeamSchema` (`pipes/family/contrib/default/schemas/team.py`): `name: str`, `description: str | None`,
  `members: list[Person]` (`Person`: `email` required `EmailStr`, `first_name`, `last_name`, `organization`).
  `TeamValidator` validates it; `DefaultValidator` does not check name uniqueness across teams.
- `team` is not in `KIND_POLICY_MAP` (`pipes/family/contrib/default/policies/DefaultUpdatePolicy.py`), so
  `BaseUpdatePolicy` applies (no impact rows). `team` is not in `VALIDATOR_MAP`, so `supports_update(team)` is false
  today. The GSC family has no `team` kind label (falls back to "Team"), no policies package (falls back to Default's)
  and inherits Default's validators.
- `EntityRelationship` rows must be deleted before an entity (PROTECT); other delete views do this explicitly.
- Other delete views (`ProjectDeleteView`, run/model/dataset) require Admin (level 5) on the project; the update flow
  requires Editor (level 3) via `user_can_update`.
- Existing pieces to reuse: `EntityUpdateBaseView` (domain), `entity_form.py` builder/reader, `entity_update.py`
  (`VALIDATOR_MAP`, `validate_metadata`, `plan_update`, `apply_update`, `user_can_update`, `owning_projects`), the embed
  pages, `FIELDS_KINDS` / `updateUrls` in the pipeline viewers, `partials/entity-form-field.html` (rows widget with
  Add/Remove), `project-left-sidebar.html` (expects the project as `entity`).
- CLAUDE.md: helpers live in `helpers/`; one view class per file; confirmations are centered modals; square corners;
  every new decision needs an ADR first; committed production bundles under `static/bundles/`.

## Approaches considered

There is one sensible way: extend the existing shared mechanisms (ADR 0030 form flow, ADR 0031 descriptor API and
drawer) to the `team` kind, add a small generic create flow beside the update flow, and give teams their own delete view.
Alternatives rejected: a React-only team editor (duplicates the form, contradicts ADR 0031); reusing
`ProjectDeleteView`-style cascade delete (would delete the affiliated models); config-upload-only creation (does not
meet "+ New Team").

## Design

### 1. Teams plug into the shared update machinery
- `VALIDATOR_MAP` gains `'team': TeamValidator`, so `supports_update(team)` is true, the form builder renders
  `TeamSchema` (members as the rows widget), the descriptor API serves team nodes, and the pipeline applies the validator
  to team edits.
- **Team name rule:** within a project the team name must be unique (case-insensitive, compared after trimming). A
  per-kind extra validation step in `entity_update.py` (a small `{kind: function}` map next to `VALIDATOR_MAP`,
  `(project, entity_or_None, proposed) -> list[str]`) runs inside `validate_metadata` for updates (every owning project
  is checked, the entity itself excluded), so the form, the pipeline drawer and both impact APIs enforce it, and in the
  create flow (the target project, no entity). On an update the rule applies **only when the trimmed, lower-cased name
  differs from the entity's current name**, so a project that already holds duplicate names (intake never checked) stays
  editable. An empty or whitespace-only name is rejected by this step if the schema lets it through.
- **Name normalisation:** for kind `team` the `name` is trimmed before validation and before it is stored (a small
  `{kind: function}` normaliser map in `entity_update.py`, applied by `apply_update` and the create flow), so the stored
  `Entity.name` and `metadata['name']` always equal what a model's `modeling_team` is compared against. The name-length
  check (`Entity.name` maximum) also applies on create.
- **Impact policy:** `TeamUpdatePolicy` in `pipes/family/contrib/default/policies/` registered for `team` in
  `KIND_POLICY_MAP`. When a team's `name` changes it reports one `warning` row per affiliated model whose
  `modeling_team` equals the old name ("`modeling_team` still says '<old>'"); no other impacts, never a conflict.

### 2. Update page
`ProjectTeamUpdateView(EntityUpdateBaseView)` (`pipes/project/views/ProjectTeamUpdateView.py`), `kind = 'team'`,
`template_name = 'entity-update.html'`, `embed_template_name = 'entity-update-embed.html'`, route
`project/<int:project_pk>/teams/<int:team_pk>/update/`, name `project_team_update`. The team is loaded as
`downstream(project).filter(kind='team')` like `ProjectTeamDetailView` (wrong project or kind = 404). Success and cancel
go to `project_team_detail`; breadcrumbs MyProject > projects > project[pk] > teams > team[pk] > Update; the left
sidebar is the project's (`get_sidebar_entity`), with Teams highlighted.

### 3. Create page
- A generic `EntityCreateBaseView` in `pipes/domain/views/EntityCreateBaseView.py`, beside the update base: class
  attributes `kind`, `template_name`; hooks `get_parent(request, **kwargs) -> Entity`, `get_success_url(entity)`,
  `get_cancel_url()`, `get_breadcrumbs()`, `get_sidebar_entity(parent)`, and `parent_label` (the relationship label from
  the parent to the new entity, `'_contains'` for teams). Permission: login, `user_can_update(user, parent, min_level=3)`.
  Schema class from `VALIDATOR_MAP[kind].SCHEMA_CLASS`.
- Flow: `GET` renders the schema-driven blank form (`build_entity_form_fields({}, schema_class)`); `POST` reads it with
  `read_entity_form_submission({}, schema_class, POST)`, validates (`validate_metadata` rules incl. the per-kind extra
  step against the parent project), and on success creates, in one transaction, `Entity(family=parent.family, kind, name
  = metadata['name'], created_by=user)`, `EntityVersion(version=1, schema_version='v1', metadata=<the proposed dict as
  read>, is_current=True, created_by=user)` and `EntityRelationship(parent, new, parent_label, created_by=user)`, then
  redirects with a success message. Errors re-render the form with the attempted values. UI-only `_` keys are dropped.
  There is no review step (creation has no impact on other entities).
- `ProjectTeamCreateView(EntityCreateBaseView)` (`pipes/project/views/ProjectTeamCreateView.py`), route
  `project/<int:pk>/teams/new/`, name `project_team_create`, template `entity-create.html` (page heading
  "New <team label>", the shared field partial, a Create and a Cancel button; the left sidebar and breadcrumbs of the
  teams pages).

### 4. List and detail pages
- `ProjectTeamListView` passes `is_editor`; `project-team-list.html` header gets a blue "+ New Team" button (label from
  `kind_labels_singular.team`) linking to `project_team_create`, shown to Editors and above only.
- `ProjectTeamDetailView` passes `is_editor` and `is_admin`, the member count and the affiliated models;
  `project-team-detail.html` header gets an **Actions** dropdown (shown to Editors and above) with **Edit**
  (`project_team_update`) and, for Admins, a Danger Zone **Delete**. Delete opens a centered Bootstrap modal:
  - **members present:** message "Remove all members before deleting the team attached to the project." with only a
    Close button (no delete form);
  - **no members:** names the team, lists the affiliated models (these keep their `modeling_team` name and lose the
    link to the team) and has Cancel and a Delete button that POSTs to `project_team_delete`.

### 5. Delete
`ProjectTeamDeleteView` (`pipes/project/views/ProjectTeamDeleteView.py`, POST only), route
`project/<int:project_pk>/teams/<int:team_pk>/delete/`, name `project_team_delete`. Admin (level 5) on the project
(superuser passes); team loaded as in the detail view (404 otherwise). If the team's current metadata has any members
the view changes nothing, adds an error message ("Remove all members before deleting the team attached to the
project.") and redirects to the team detail page. Otherwise, in one transaction, it deletes every
`EntityRelationship` where the team is source or target, then the team `Entity` (its versions go with it), adds a
success message and redirects to the teams list. It never touches any other entity.

### 6. Pipeline team node
`FIELDS_KINDS` in `AttributePanel.jsx` gains `team`; `project-pipeline.html` adds `team` to `updateUrls` (the
`project_team_update` URL with the `__pk__` placeholder, same technique as `project_run`). The descriptor API, drawer,
embed pages, refresh and `_`-key rules apply unchanged. Production bundles are rebuilt and committed.

### 7. Docs and tests
- New ADR 0032 (team management: create/update/delete rules, delete block, name rule, policy, pages); updates to ADR
  0030 (enabled kinds), 0031 (served kinds), 0003 (permission table), 0007 (teams pages), CLAUDE.md tree,
  `docs/claude/02-project-structures.md`.
- Tests: create view (permission matrix, creation of entity/version/`_contains` link and family, duplicate name, bad
  email, blank form errors keep attempted values, `_` keys dropped, wrong project 404); update view (access, review,
  apply, rename uniqueness, `updated_by`, embed); policy (rename warns affiliated models whose `modeling_team` matches,
  no warning otherwise, never a conflict); delete (Admin only, members block with message and no change, delete with no
  members removes only the team and its relationships and keeps affiliated models, wrong project 404, anonymous);
  list/detail templates (button and Actions visibility per role; modal variants); pipeline templates (`updateUrls.team`);
  descriptor API serves a team and a Viewer can read it.

## My calls (marked so they can be corrected)
- Team names are unique within a project, case-insensitive, trimmed; on an update the rule applies only when the name
  changes (existing duplicates stay editable); team names are stored trimmed.
- Creating a team links nothing but the project (`_contains`): models whose `modeling_team` already equals the new
  name are not linked automatically (no `affiliated` edges are added), and a deleted-then-recreated team is not
  relinked. A rename only warns. The ADR states this.
- Deleting a team also drops its rows from `ConfigRecord.entities` and `diagram.entities` (their M2M rows cascade);
  that is accepted.
- A blank members row is ignored by the form reader (existing behaviour) and a row with data but no valid email is a
  validation error; duplicate member emails within a team are allowed. A test proves a team with members can be emptied
  through the form, because the delete block depends on it.
- Create has no review step; create and edit need Editor (level 3), delete needs Admin (level 5).
- "Members" means the team's own `members` list; affiliated models do not block deletion and survive it.
- A rename does not edit models; it adds warnings to the impact review.
- A generic create base view in the domain app (`parent_label` hook) rather than a team-only view.
- ADR number 0032.

## Left to the builder
- Exact page copy, icons and spacing; template name details beyond those listed.
- Whether the per-kind extra-validation map lives in `entity_update.py` or a sibling helper module in
  `pipes/domain/helpers/`.
- How the create page lays out the form (single card like the update page is fine).
