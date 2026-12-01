# ADR 0032 — Project Team Management: Create, Update and Delete

**Date:** 2026-11-30
**Updated:** 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

A project's teams are entities of kind `team` (ADR 0007). Config intake (`pipes/config/apis/ConfigSubmitAPI.py`) creates
them and links `project -[_contains]-> team`; a team that a model names in `ModelSchema.modeling_team` is linked
`team -[affiliated]-> model` by exact name. `PipelineLoadAPI` hides `_`-labelled edges, so the project pipeline shows team
nodes and their `affiliated` edges. `downstream(project)` includes the teams through `_contains`, which is how
`ProjectTeamListView` (`project_team_list`, `project/<pk>/teams/`) and `ProjectTeamDetailView` (`project_team_detail`,
`project/<project_pk>/teams/<team_pk>/`) find them.

`TeamSchema` (`pipes/family/contrib/default/schemas/team.py`) has `name`, an optional `description` and `members`, a list of
`Person` (`email`, `first_name`, `last_name`, `organization`); `TeamValidator` validates it. `DefaultValidator` does not
check team names against each other. The IFAC family inherits Default's team validator and policies and has no `team` kind
label of its own, so its pages show "Team".

Entity update (ADR 0030) and the pipeline panel's structured view and embedded drawer (ADR 0031) are enabled per kind
through `VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`, and a kind's impact plan comes from
`KIND_POLICY_MAP` (`pipes/family/contrib/default/policies/DefaultUpdatePolicy.py`). Config intake is the bulk route for
team attributes; the UI needs create, edit and delete for a single team as well.

`EntityRelationship` rows are protected: a delete of an entity must first delete the relationships that name it. The
generic cascade `downstream(entity)` follows every relationship, including `affiliated`, so applying it to a team
reaches the models the team is affiliated with. `ProjectDeleteView` and the run, model and dataset delete views require
Admin (level 5); the update flow requires Editor (level 3) through `user_can_update`.

---

## Decision

Teams are managed like the other project entities: created from the teams list page, edited and deleted from the team
detail page, and shown and edited through the structured view and drawer of the project pipeline. They plug into the
shared mechanisms of ADR 0030 and ADR 0031. Teams use a generic create flow beside the update flow and a delete view
that
removes only the team and its own relationships.

### 1. Pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_team_create` | `project/<int:pk>/teams/new/` | `ProjectTeamCreateView` | GET, POST | Editor (3) |
| `project_team_update` | `project/<int:project_pk>/teams/<int:team_pk>/update/` | `ProjectTeamUpdateView` | GET, POST | Editor (3) |
| `project_team_delete` | `project/<int:project_pk>/teams/<int:team_pk>/delete/` | `ProjectTeamDeleteView` | POST | Admin (5) |

Each view is a class in its own file under `pipes/project/views/`. Every view requires login; a superuser passes every
role check. A team is resolved as `downstream(project).filter(kind='team')`, exactly as `ProjectTeamDetailView` does, so
a team of another project, or an entity of another kind, is a 404. On the create and update pages the 404 comes before
the permission check; the delete view checks the Admin role on the project first and then resolves the team. On the
update page the breadcrumbs run MyProject, Projects, the project, Teams, the team, then Update; on the create page they
run MyProject, Projects, the project, Teams, then "New <team label>". The left sidebar is the project's. Under IFAC,
which has no `team` kind label, `get_kind_label` falls back to the title-cased kind name and appends `s` (unless the
name
already ends in `s`) for the plural, so the crumb reads "Teams".

### 2. Teams plug into the shared update machinery

- `VALIDATOR_MAP` has the entry `'team': TeamValidator`, so `supports_update(team)` is true. The form builder renders
  `TeamSchema` (`members` as the rows widget with Add and Remove), `GET /api/entity/<pk>/fields/` serves team nodes
  (ADR 0031 §1), `ImpactApplyAPI` validates team edits with `TeamValidator` (`ImpactAnalyzeAPI` only plans), and `team` is a served
  kind of the pipeline panel.
- `ProjectTeamUpdateView(EntityUpdateBaseView)` sets `kind = 'team'`, `template_name = 'entity-update.html'` and
  `embed_template_name = 'entity-update-embed.html'`. The edit, review and apply flow, the impact review, the stale-form
  protection and the embed mode are those of ADR 0030 §4 and ADR 0031 §4. Apply and Cancel return to
  `project_team_detail`.

### 3. Team name rule

Within one project a team name is required and unique, compared case-insensitively after trimming. The rules live in
`pipes/domain/helpers/team_rules.py` (`team_name_errors`, `normalise_team_metadata`, `team_has_members`) and plug into
`entity_update.py` through two `{kind: function}` maps next to `VALIDATOR_MAP`:

- `EXTRA_VALIDATORS` holds per-kind rules beyond the schema, with the signature
  `(owning projects, entity_or_None, proposed) -> list[str]`; `'team'` maps to `team_name_errors`.
  `validate_metadata` runs the entry for the entity's kind, so the update form, the pipeline drawer and `ImpactApplyAPI`
  enforce it. `validate_new_metadata(kind, parent, proposed) -> (normalised, errors)` runs the schema validator, the name
  length check and the same entry with `[parent]` and no entity, for the create flow.
- `NORMALISERS` holds per-kind clean-up applied before validation and storage; `'team'` maps to
  `normalise_team_metadata`, which strips surrounding whitespace from a string `name`. `normalise_metadata(kind,
  metadata)` applies it, and `apply_update` and the create flow call it, so `Entity.name` and `metadata['name']` equal
  the string a model's `modeling_team` is compared against. The `Entity.name` maximum length is checked on create as
  well as on update.

Rules of `team_name_errors`:

- An empty or whitespace-only (or missing) name is rejected with "Field 'name': a team name is required."
- A name that matches another team of the project (trimmed, case-insensitive) is rejected with "A team named '<name>'
  already exists in this project." On an update every owning project is checked and the entity itself is excluded.
- The uniqueness check runs only when the trimmed, lower-cased proposed name differs from the entity's current name, so
  a project that already holds duplicate names (intake does not check them) stays editable.

### 4. Update policy

`TeamUpdatePolicy` (`pipes/family/contrib/default/policies/TeamUpdatePolicy.py`) is registered for `team` in
`KIND_POLICY_MAP`. When a team's `name` changes, it reports one `warning` row per model that the team has a
relationship to (any relationship from the team to the model, `affiliated` in practice) and whose `modeling_team` equals the old name, on the field `modeling_team`, worded
"Model '<model name>' names this team as its modeling team ('<old name>'); renaming the team leaves that model
unmatched." It reports no other impact and never a
`conflict`, so a rename can always be applied. Model metadata is not edited by a rename; the warning tells the user which
models name the old team. IFAC resolves the same policy through Default's `KIND_POLICY_MAP` (ADR 0030 §6).

### 5. Create flow

`EntityCreateBaseView` (`pipes/domain/views/EntityCreateBaseView.py`) implements creation once, beside
`EntityUpdateBaseView`, and names no project URL, template or breadcrumb. A subclass supplies the class attributes
`kind` (a kind in `VALIDATOR_MAP`), `template_name` and `parent_label`, the relationship label from the parent to the
new entity (`'_contains'` for teams), and the hooks `get_parent(request, **kwargs) -> Entity`, `get_success_url(entity)`,
`get_cancel_url(parent)`, `get_breadcrumbs(parent)` and `get_sidebar_entity(parent)`. A missing `template_name`,
`parent_label` or a `kind` without a validator raises `ImproperlyConfigured`. Access: login and
`user_can_update(user, parent, min_level=3)`. The schema class is `VALIDATOR_MAP[kind].SCHEMA_CLASS`.

1. `GET` renders the blank schema-driven form from `build_entity_form_fields({}, schema_class)`.
2. `POST` reads the form with `read_entity_form_submission({}, schema_class, post)` and calls `validate_new_metadata`
   (§3), which drops top-level `_` keys (`strip_ui_keys`), normalises the name and validates against the parent project.
   Errors re-render the form with the attempted values. The POST `action` value is not inspected.
3. On success `create_entity_from_metadata(kind, parent, parent_label, metadata, user)`
   (`pipes/domain/helpers/entity_create.py`) creates, in one transaction,
   `Entity(family=parent.family, kind, name=metadata['name'], created_by=user)`,
   `EntityVersion(version=1, schema_version='v1', metadata=<the normalised dict>, is_current=True, created_by=user,
   updated_by=user)` and `EntityRelationship(parent, new entity, parent_label, created_by=user)`. The view redirects to
   `get_success_url(entity)` with the success message `<label> "<name>" created.`

Blank form values are omitted from the metadata, so a team created without member rows stores no `members` key. There
is no review step: creating a team has no impact on other entities.

`ProjectTeamCreateView` (`project_team_create`) resolves the parent as the `project` entity and uses the template
`entity-create.html` (under `pipes/project/templates/`), which shows the heading "New <team label>" (the family's
singular kind label), a validation alert listing the errors, the shared field partial `partials/entity-form-field.html`,
a Create button and a Cancel button; it loads `entity-update.js` for the repeatable member rows. The Create button is
disabled when the form is submitted (an inline script, after the browser has captured the form data), so a double
click creates one team. The new team's detail
page is the success URL; Cancel returns to the teams list.

Creating a team links the project (`_contains`) and nothing else. Models whose `modeling_team` already equals the new
name receive no `affiliated` edge, and a deleted team that is created again is not relinked. Links between a team and
models come from config intake.

### 6. List and detail pages

- `ProjectTeamListView` passes `is_editor`. `project-team-list.html` shows a blue "New <team label>" button (with a plus
  icon) linking to `project_team_create` to Editors and above.
- `ProjectTeamDetailView` passes `is_editor`, `is_admin`, `has_members` (`team_has_members`), the member count and the
  affiliated models. `project-team-detail.html` shows an **Actions** dropdown to Editors and above, with **Edit**
  (`project_team_update`) and, to Admins, a Danger Zone **Delete**; the delete modal is rendered only for Admins.
- **Delete** opens a centered Bootstrap modal in one of two variants:
  - **The team has members:** the modal shows "Remove all members before deleting the team attached to the project.",
    a Close button and an "Edit <team label>" link button to `project_team_update`. It has no delete form and no
    delete button.
  - **The team has no members:** the modal names the team, lists the affiliated models (they keep their
    `modeling_team` name and lose the link to the team) and has a Cancel button and a Delete button that POSTs to
    `project_team_delete`.

### 7. Delete rules

`ProjectTeamDeleteView` accepts POST only and requires Admin (level 5) on the project.

- **Members block deletion.** "Members" means the team's own `members` list in its current metadata
  (`team_has_members`). When it is non-empty the view changes nothing, adds the error message (tagged `danger`, so it
  renders as a red alert) "Remove all members before deleting the team attached to the project." and redirects to the
  team detail page. The modal (§6) and the server enforce the same rule, so a direct POST is refused the same way.
  Affiliated models do not block deletion.
- **A team with no members is deleted** after the modal confirmation. In one transaction the view deletes every
  `EntityRelationship` in which the team is source or target, then the team `Entity` (its versions are deleted with it),
  adds a success message and redirects to the teams list.
- **Only the team and its own relationships are removed.** The view never calls the `downstream()` cascade to choose
  what to delete and never touches another entity: affiliated models stay, keep their metadata, and lose the link to the
  team. The team's rows in `ConfigRecord.entities` and `diagram.entities` go with it, because those many-to-many rows
  cascade. Access-binding rows that name the deleted team are left in place, as the other delete views leave them.

A team's members are removed by editing the team (§2): a blank members row is ignored by the form reader, so deleting
every row and applying leaves an empty `members` list. A row that has data but no valid email is a validation error,
and duplicate member emails within a team are allowed.

### 8. Pipeline team node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` is `['project', 'project_run', 'team']`, and
`project-pipeline.html` has `team` in its `updateUrls` map, built from the `project_team_update` URL with the
`__pk__` placeholder for the team's entity pk (ADR 0031 §5). The panel shows the structured view of a team, and its
Edit button opens `project_team_update` in the drawer for a user whose descriptor reports `can_edit`. The descriptor
API, drawer, embed pages, refresh and `_`-key rules are those of ADR 0031. The run pipeline has no team nodes. The
bundles under `static/bundles/` are committed production builds; the team node works because the bundle contains
`team` in `FIELDS_KINDS` and the page supplies `updateUrls.team`.

### 9. Scope limits

- A team belongs to one project and has no access control of its own; access is the project's.
- Config intake stays the way teams arrive in bulk; the team pages add no "From Config" entry.
- A team stays in the project that contains it.

### 10. Persistence

No migration. Team metadata stays JSON on the current `EntityVersion`.

---

## Alternatives Considered

- **A React-only team editor in the pipeline panel.** Duplicates the schema-driven form and its validation in
  JavaScript, and contradicts the single-source approach of ADR 0031. Rejected.
- **Delete through the `downstream()` cascade, as the project delete views do.** The cascade follows `affiliated` edges
  and would delete the models of the team. Rejected: delete removes the team and its relationships only.
- **Creation by config upload only.** Does not provide a "+ New Team" action on the teams list. Rejected.
- **Block deletion while affiliated models exist.** Models carry the team name as text and survive without the link, so
  the link alone is not a reason to refuse. Rejected: only the team's own `members` list blocks deletion.
- **Rewrite `modeling_team` on affiliated models when a team is renamed.** Edits entities the user did not open and
  bypasses their own review. Rejected: the impact review warns instead.
- **A team-only create view.** Rejected: `EntityCreateBaseView` with a `parent_label` attribute serves any child kind of a
  parent entity, as `EntityUpdateBaseView` serves any kind.

---

## Consequences

- A team is created, edited and deleted in the UI, and the pipeline team node is readable and editable with the same
  widgets, validation and impact review as the project and project run nodes.
- Team names are unique per project for every new name and every rename, and stored trimmed. A project that already
  holds duplicate names stays editable until a name changes.
- A rename leaves models whose `modeling_team` holds the old name unchanged; the review lists them as warnings.
- A team with members cannot be deleted until its members are removed; the user empties the `members` list through the
  edit form first.
- Deleting a team detaches its affiliated models and does not delete them; creating a team with an existing model's
  `modeling_team` name does not attach them.
- Another child kind under a parent entity can reuse `EntityCreateBaseView` by supplying `parent_label`.
- Teams under IFAC use the same validator, policy and pages, with the label "Team".

---

## Related

- ADR 0003 — User authorization (Editor to create and edit, Admin to delete)
- ADR 0007 — Default family kinds and hierarchy (the `team` kind and its relationships)
- ADR 0015 — Entity attribute update with impact plan
- ADR 0030 — Entity update (the form flow, shared module and validator map teams join)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
