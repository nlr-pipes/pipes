# ADR 0032 — Project Team Management: Create, Update and Delete

**Date:** 2026-11-30
**Updated:** 2026-11-30
**Status:** Proposed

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
through `VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`. `team` has no entry in `VALIDATOR_MAP` and none in
`KIND_POLICY_MAP` (`pipes/family/contrib/default/policies/DefaultUpdatePolicy.py`), so a team cannot be edited through
the shared update flow and its impact plan is the empty `BaseUpdatePolicy` plan. The team pages are read-only, and a
team's attributes can be created only from a config upload.

`EntityRelationship` rows are protected: a delete of an entity must first delete the relationships that name it. The
generic cascade `downstream(entity)` follows every relationship, including `affiliated`, so applying it to a team
reaches the models the team is affiliated with. `ProjectDeleteView` and the run, model and dataset delete views require
Admin (level 5); the update flow requires Editor (level 3) through `user_can_update`.

---

## Decision

Teams are managed like the other project entities: created from the teams list page, edited and deleted from the team
detail page, and shown and edited through the structured view and drawer of the project pipeline. They plug into the
shared mechanisms of ADR 0030 and ADR 0031; this ADR adds a generic create flow beside the update flow and a delete view
that removes only the team.

### 1. Pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_team_create` | `project/<int:pk>/teams/new/` | `ProjectTeamCreateView` | GET, POST | Editor (3) |
| `project_team_update` | `project/<int:project_pk>/teams/<int:team_pk>/update/` | `ProjectTeamUpdateView` | GET, POST | Editor (3) |
| `project_team_delete` | `project/<int:project_pk>/teams/<int:team_pk>/delete/` | `ProjectTeamDeleteView` | POST | Admin (5) |

Each view is a class in its own file under `pipes/project/views/`. Every view requires login; a superuser passes every
role check. A team is resolved as `downstream(project).filter(kind='team')`, exactly as `ProjectTeamDetailView` does, so
a team of another project, or an entity of another kind, is a 404 before any permission check. Breadcrumbs run MyProject,
Projects, the project, Teams, then the team (update) or the page title (create). The left sidebar is the project's, with
Teams highlighted.

### 2. Teams plug into the shared update machinery

- `VALIDATOR_MAP` has the entry `'team': TeamValidator`, so `supports_update(team)` is true. The form builder renders
  `TeamSchema` (`members` as the rows widget with Add and Remove), `GET /api/entity/<pk>/fields/` serves team nodes
  (ADR 0031 §1), `ImpactAnalyzeAPI` and `ImpactApplyAPI` validate team edits with `TeamValidator`, and `team` is a served
  kind of the pipeline panel.
- `ProjectTeamUpdateView(EntityUpdateBaseView)` sets `kind = 'team'`, `template_name = 'entity-update.html'` and
  `embed_template_name = 'entity-update-embed.html'`. The edit, review and apply flow, the impact review, the stale-form
  protection and the embed mode are those of ADR 0030 §4 and ADR 0031 §4. Apply and Cancel return to
  `project_team_detail`.

### 3. Team name rule

Within one project a team name is unique, compared case-insensitively after trimming. The rule is a per-kind extra
validation step: a `{kind: function}` map in `entity_update.py`, next to `VALIDATOR_MAP`, whose functions have the
signature `(project, entity_or_None, proposed) -> list[str]` and return error strings. `validate_metadata` runs the step
for the entity's kind, so the update form, the pipeline drawer and both impact APIs enforce it, and the create flow
calls it with the target project and no entity.

- On an update every owning project is checked and the entity itself is excluded. The rule applies only when the
  trimmed, lower-cased proposed name differs from the entity's current name, so a project that already holds duplicate
  names (intake does not check them) stays editable.
- An empty or whitespace-only name is rejected by this step when the schema lets it through.
- A `{kind: function}` normaliser map in `entity_update.py` trims a team's `name` before validation and before it is
  stored. `apply_update` and the create flow apply it, so `Entity.name` and `metadata['name']` equal the string a model's
  `modeling_team` is compared against. The `Entity.name` maximum length is checked on create as well as on update.

### 4. Update policy

`TeamUpdatePolicy` (`pipes/family/contrib/default/policies/TeamUpdatePolicy.py`) is registered for `team` in
`KIND_POLICY_MAP`. When a team's `name` changes, it reports one `warning` row per affiliated model whose `modeling_team`
equals the old name, worded "`modeling_team` still says '<old name>'". It reports no other impact and never a
`conflict`, so a rename can always be applied. Model metadata is not edited by a rename; the warning tells the user which
models name the old team. IFAC resolves the same policy through Default's `KIND_POLICY_MAP` (ADR 0030 §6).

### 5. Create flow

`EntityCreateBaseView` (`pipes/domain/views/EntityCreateBaseView.py`) implements creation once, beside
`EntityUpdateBaseView`, and names no project URL, template or breadcrumb. A subclass supplies the class attributes `kind`
and `template_name` and the hooks `get_parent(request, **kwargs) -> Entity`, `get_success_url(entity)`,
`get_cancel_url()`, `get_breadcrumbs()`, `get_sidebar_entity(parent)` and `parent_label`, the relationship label from
the parent to the new entity (`'_contains'` for teams). Access: login and `user_can_update(user, parent, min_level=3)`.
The schema class is `VALIDATOR_MAP[kind].SCHEMA_CLASS`.

1. `GET` renders the blank schema-driven form from `build_entity_form_fields({}, schema_class)`.
2. `POST` reads the form with `read_entity_form_submission({}, schema_class, post)`, drops top-level `_` keys
   (`strip_ui_keys`), normalises the name (§3) and runs `validate_metadata` including the per-kind step against the
   parent project. Errors re-render the form with the attempted values.
3. On success one transaction creates `Entity(family=parent.family, kind, name=metadata['name'], created_by=user)`,
   `EntityVersion(version=1, schema_version='v1', metadata=<the proposed dict>, is_current=True, created_by=user)` and
   `EntityRelationship(parent, new entity, parent_label, created_by=user)`. The view redirects to
   `get_success_url(entity)` with a success message.

There is no review step: creating a team has no impact on other entities.

`ProjectTeamCreateView` (`project_team_create`) uses the template `entity-create.html`, which shows the heading
"New <team label>" (the label from `kind_labels_singular`), the shared field partial `partials/entity-form-field.html`,
a Create button and a Cancel button. The new team's detail page is the success URL; Cancel returns to the teams list.

Creating a team links the project (`_contains`) and nothing else. Models whose `modeling_team` already equals the new
name receive no `affiliated` edge, and a deleted team that is created again is not relinked. Links between a team and
models come from config intake.

### 6. List and detail pages

- `ProjectTeamListView` passes `is_editor`. `project-team-list.html` shows a blue "+ New <team label>" button linking to
  `project_team_create` to Editors and above.
- `ProjectTeamDetailView` passes `is_editor`, `is_admin`, the member count and the affiliated models.
  `project-team-detail.html` shows an **Actions** dropdown to Editors and above, with **Edit** (`project_team_update`)
  and, to Admins, a Danger Zone **Delete**.
- **Delete** opens a centered Bootstrap modal in one of two variants:
  - **The team has members:** the modal shows "Remove all members before deleting the team attached to the project."
    and a Close button. It has no delete form.
  - **The team has no members:** the modal names the team, lists the affiliated models (they keep their
    `modeling_team` name and lose the link to the team) and has a Cancel button and a Delete button that POSTs to
    `project_team_delete`.

### 7. Delete rules

`ProjectTeamDeleteView` accepts POST only and requires Admin (level 5) on the project.

- **Members block deletion.** "Members" means the team's own `members` list in its current metadata. When it is
  non-empty the view changes nothing, adds the error message "Remove all members before deleting the team attached to the
  project." and redirects to the team detail page. The modal (§6) and the server enforce the same rule, so a direct POST
  is refused the same way. Affiliated models do not block deletion.
- **A team with no members is deleted** after the modal confirmation. In one transaction the view deletes every
  `EntityRelationship` in which the team is source or target, then the team `Entity` (its versions are deleted with it),
  adds a success message and redirects to the teams list.
- **Only the team and its own relationships are removed.** The view never calls the `downstream()` cascade and never
  touches another entity: affiliated models stay, keep their metadata, and lose the link to the team. The team's rows
  in `ConfigRecord.entities` and `diagram.entities` go with it, because those many-to-many rows cascade.

A team's members are removed by editing the team (§2): a blank members row is ignored by the form reader, so deleting
every row and applying leaves an empty `members` list. A row that has data but no valid email is a validation error,
and duplicate member emails within a team are allowed.

### 8. Pipeline team node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` includes `team`, and `project-pipeline.html` adds `team` to
its `updateUrls` map with the `project_team_update` URL and the `__pk__` placeholder for the team's entity pk (ADR 0031
§5). The panel shows the structured view of a team, and its Edit button opens `project_team_update` in the drawer for a
user whose descriptor reports `can_edit`. The descriptor API, drawer, embed pages, refresh and `_`-key rules are those of
ADR 0031. The run pipeline has no team nodes. The production bundles under `static/bundles/` are rebuilt and committed
with the change.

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
- **A team-only create view.** Rejected: `EntityCreateBaseView` with a `parent_label` hook serves any child kind of a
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
- A decision that adds a child kind under a parent entity reuses `EntityCreateBaseView`.
- Teams under IFAC use the same validator, policy and pages, with the label "Team".

---

## Related

- ADR 0003 — User authorization (Editor to create and edit, Admin to delete)
- ADR 0007 — Default family kinds and hierarchy (the `team` kind and its relationships)
- ADR 0015 — Entity attribute update with impact plan
- ADR 0030 — Entity update (the form flow, shared module and validator map teams join)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
