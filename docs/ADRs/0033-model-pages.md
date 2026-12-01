# ADR 0033 — Model Pages: Readable Detail, Update Page and Pipeline Node

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

A model is an entity of kind `model` (ADR 0007; "Tool" under IFAC). Config intake (`pipes/config/apis/ConfigSubmitAPI.py`)
creates it under a project run (`project_run -[requires]-> model`) and links the team that `ModelSchema.modeling_team`
names, matched by exact name (`team -[affiliated]-> model`). A model performs model runs (`model -[performs]-> model_run`)
and hands data to other models (`model -[handoff]-> model`, per project run). `downstream(project)` reaches the model
through its project runs.

`ModelSchema` (`pipes/family/contrib/default/schemas/model.py`) has `name`, an optional `display_name`, `type`,
`description`, `modeling_team`, `assumptions` (list of strings), `requirements` (dict), `scheduled_start`,
`scheduled_end`, `expected_scenarios` (list of strings), `scenario_mappings` (list of `ScenarioMapping`, each with
`model_scenario`, a `project_scenarios` list, `description` and an `other` dict) and `other` (dict). `ModelValidator`
(`pipes/family/contrib/default/validators/ModelValidator.py`) validates the schema and requires `scheduled_start` to be
before `scheduled_end`. `ModelUpdatePolicy` is registered for `model` in `KIND_POLICY_MAP` and warns the project runs whose
`topology` names a renamed model; the model's own rows (field types, dates) come from the field rules of ADR 0038. The
IFAC family inherits Default's schema, validator and policy.

The model detail page (`project_model_detail`, `ProjectModelDetailView`) lists the model's team and model runs and
confirms Delete in a centered Bootstrap modal. Entity update (ADR 0030) is enabled per kind by an entry in
`VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`; the map holds `project`, `project_run`, `team`, `model`,
`model_run`, `dataset` and `task`, and a kind outside it is edited in the pipeline panel with the raw metadata editor of
ADR 0031 §2. The delete view (`project_model_delete`) cascades through `downstream(model)` and requires Admin (level 5).

A model's link to its team is a relationship, while its `modeling_team` is text in its metadata (ADR 0032 §4 states the
same split for a team rename). An edit of `modeling_team` has to keep the two consistent, which the generic update flow
does not do.

---

## Decision

Models are shown readably, edited through the shared update flow and shown with the structured view and edit drawer in
the pipeline. The decisions of §2 to §5 are series-wide: ADR 0034 (model run), ADR 0035 (dataset) and ADR 0036 (task)
reuse them for their kinds.

### 1. Model pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_model_detail` | `project/<int:project_pk>/models/<int:model_pk>/` | `ProjectModelDetailView` | GET | Viewer (1) |
| `project_model_update` | `project/<int:project_pk>/models/<int:model_pk>/update/` | `ProjectModelUpdateView` | GET, POST | Editor (3) |
| `project_model_delete` | `project/<int:project_pk>/models/<int:model_pk>/delete/` | `ProjectModelDeleteView` | POST | Admin (5) |

`ProjectModelUpdateView(EntityUpdateBaseView)` sets `kind = 'model'`, `template_name = 'entity-update.html'` and
`embed_template_name = 'entity-update-embed.html'`, in its own file under `pipes/project/views/`. It resolves the model as
`downstream(project).filter(kind='model')`, exactly as `ProjectModelDetailView` does, so a model of another project, or
an entity of another kind, is a 404; the 404 comes before the permission check. Access is `user_can_update(user, model,
3)` (ADR 0030 §2): a superuser, or a user with Editor on the model or on any project that owns it. Viewer and Contributor
receive `PermissionDenied`. Apply and Cancel return to `project_model_detail`. The breadcrumbs run MyProject, Projects,
the project, Models, the model, then Update. The left sidebar is the project's (`get_sidebar_entity` returns the
project) and its Models item is active on `project_model_update`. Kind labels come from the family, so IFAC shows "Tool"
and "Tools".

`VALIDATOR_MAP` has the entry `'model': ModelValidator`. The form builder renders `ModelSchema`: `assumptions` and
`expected_scenarios` as `list` widgets, `requirements` and `other` as `dict` widgets, `scenario_mappings` as the rows
widget whose rows carry a `project_scenarios` list and an `other` dict. The edit, review and apply flow, the impact
review (`ModelUpdatePolicy`), the stale-form protection and the embed mode are those of ADR 0030 §4 and ADR 0031 §4.
The update page validates model edits with `ModelValidator`, and `GET /api/entity/<pk>/fields/` serves the
model's field tree. The impact review can block a model edit when a rule gives a `conflict` (ADR 0038). A rename leaves every relationship, including `handoff` edges, in place because
relationships are keyed by entity, not by name.

### 2. Short update routes keyed on the entity

An update route for a kind below the project is keyed by the project and the entity alone, not by the nested ancestry of
the kind's detail page, because the pipeline node knows only its own pk. The four kinds of the series use:

| Kind | URL name | Route |
|---|---|---|
| `model` | `project_model_update` | `project/<project_pk>/models/<model_pk>/update/` |
| `model_run` | `project_model_run_update` | `project/<project_pk>/model-runs/<model_run_pk>/update/` |
| `dataset` | `project_dataset_update` | `project/<project_pk>/datasets/<dataset_pk>/update/` |
| `task` | `project_task_update` | `project/<project_pk>/tasks/<task_pk>/update/` |

The entity is `downstream(project).filter(kind=<kind>)`, so a pk of another project or another kind is a 404. The detail
routes of a model and of a task are keyed by the project and the entity, so their success and cancel URL is the kind's
detail URL with those two pks. The detail routes of a model run and of a dataset carry the ancestry, so the update view
computes the missing URL arguments from the entity's incoming `performs`, `produced` and `requires` edges (lowest pk if
several qualify), with the same lookups as the detail view, and answers 404 when a link is missing (ADR 0034 §2,
ADR 0035 §2). The sidebar entity is the project in every case.

### 3. One read-only display component for the detail pages

The detail pages of the four kinds show an entity's metadata through one server-rendered component built from the same
field tree as the update form and the pipeline panel, so every detail page shows every schema field and a field added to
a schema appears with no template change.

- `pipes/domain/helpers/entity_view.py` holds `build_view_sections(fields)` and `entity_view_context(entity)`.
  `build_view_sections` takes the field descriptors (`fields_to_dicts` of `build_entity_form_fields`, the structure that
  `GET /api/entity/<pk>/fields/` serves) and returns `{'overview': [{'label', 'text'}], 'sections': [...]}`, with the
  rules of `buildViewModel` in `reactflow/src/common/panelLogic.js` (ADR 0031 §2): scalar fields (text, textarea,
  number, date, checkbox, select) form the Overview in schema order and an empty value shows as "—"; a `group` is
  label/value rows without a count badge; `rows` is a table with one column per sub-field; `list` is a one-column striped table in the panel (bullets on the detail page); `dict`,
  `json` and `readonly` are key/value rows with nested values formatted recursively; nothing is truncated; sections with
  more than 5 items start collapsed. `entity_view_context(entity)` resolves the schema class
  (`schema_class_for`), builds the descriptors from the current metadata and returns the view model, or `None` for a kind
  without a schema. Top-level `_` keys never appear (ADR 0031 §6).
- **Labels come from the field name.** Every label of the display (an Overview row, a section title, a pair, a table
  column and each part of a nested `Parent: Child` pair) is the field name with its underscores shown as spaces and its
  first letter capitalised: `scheduled_start` reads "Scheduled start", `scenario_mappings` "Scenario mappings" and
  `registration_author` "Registration author". The schema title is not used, so a title that is not a label does not
  reach the page. The labels of the update form and the descriptor API (`FormField.label`) are unchanged. The keys of a
  stored `dict` are data and are shown as stored.
- **Dates.** A `date` value that is a bare date or a midnight timestamp (`YYYY-MM-DD`, optionally followed by
  `T00:00`, `T00:00:00`, fractional zeros and a UTC offset of zero) shows as `YYYY-MM-DD`; any other text, including a
  timestamp with a time of day, shows whole. The rule is `date_text` in `pipes/domain/helpers/entity_form.py`, the one the
  update form uses for its date inputs.
- **Impossible values.** A value a scalar field cannot hold (a list, a dict or a boolean in a text field) shows
  readably: a list as its items joined by a comma and a space, a dict as `key: value` pairs joined the same way, a
  boolean as "Yes" or "No", never as a Python representation.
- **Links.** A displayed value that is a single `http://` or `https://` URL (trimmed, no whitespace inside) is shown as
  a link that opens in a new tab with `rel="noopener noreferrer"`: in an Overview row, a pair, a list item and a table
  cell. `link_target` in `entity_view.py` decides, and the `entity_text` filter of
  `pipes/project/templatetags/entity_view_tags.py` builds the anchor with `format_html`, so the URL and its text are
  escaped; no other scheme (`javascript:`, `data:`, `ftp:`) is ever linked.
- `pipes/project/templates/partials/entity-view-sections.html` renders that view model: the Overview table (its label
  cell wraps long words with `overflow-wrap:anywhere`) and one collapsible `<details>` per section, with table sections
  scrollable horizontally. User text is escaped by the template engine and the partial never uses `|safe`.
- Each detail page includes the partial for the entity's metadata and keeps its own relationship content (runs,
  datasets, tasks, team, the delete modal, breadcrumbs, sidebar).

The Python view model and the React `buildViewModel` implement one rule set (structure, labels, dates and links); the
parity cases of `reactflow/tests/panelLogic.test.js` are mirrored in `pipes/domain/tests/test_entity_view.py`.

### 4. Post-apply hooks

`pipes/domain/helpers/entity_update.py` has a map `POST_APPLY_HOOKS: dict[str, Callable[[Entity, dict, dict, user],
None]]` beside `VALIDATOR_MAP`. `apply_update` calls the entry for the entity's kind inside its transaction, after the
version is saved and the name is synced, with `(entity, old_metadata, new_metadata, user)`, where both dicts have their
`_` keys stripped and the kind's normaliser applied. A refused apply (a `conflict`, a validation error, no current
version) runs no hook. An exception from a hook rolls back the whole apply, so a metadata change and its dependent
relationships are written together or not at all. The update page applies through `apply_update` and so runs the hook. A kind without an entry runs nothing.

### 5. The model team-link rule

`model` registers `sync_model_team_link` (`pipes/domain/helpers/model_rules.py`). The rule keeps the `affiliated` edge
consistent with `modeling_team`:

1. It acts only when the trimmed `modeling_team` differs between the old and the new metadata. Any other edit, and a
   change of whitespace only, leaves every relationship alone.
2. On a change it deletes every `EntityRelationship(label='affiliated', target=<model>)`.
3. It then looks for a team of kind `team` in `downstream(project)` of any project that owns the model
   (`owning_projects`) whose name (its metadata `name`, falling back to the entity name) equals the new `modeling_team`
   once both are trimmed (intake matches by exact name; the match is case-sensitive). Owning projects are tried in pk
   order and the first match wins. If one exists it creates `affiliated` team to model with `created_by=user`.
4. A `modeling_team` that names no team of the project leaves the model without an `affiliated` edge. The model keeps the
   text.

The rule never edits a team and never edits `modeling_team` to match a team: the metadata the user typed is stored as
typed, and only the relationship follows it. Team names are unique per project (ADR 0032 §3), so the lookup has at most
one match per project.

### 6. Enum fields

An enum-typed schema field is a `select` widget in the form builder, the descriptor API and the display component. The
widget is part of the task pages (ADR 0036, `TaskSchema.status`). `ModelSchema` has no enum field, so the model pages do
not use it.

### 7. Detail page and Actions menu

`ProjectModelDetailView` passes `is_contributor`, `is_editor` (Editor on the project, superuser bypass) and `is_admin`.
`project-model-detail.html` keeps its relationship content and shows the model's metadata through the display component
(§3). It keeps the affiliated team block, the model runs table (direct `performs` relationships), the "From Config" menu
for model runs (Contributors and above), the breadcrumbs and the project sidebar.

The Actions dropdown is shown to Editors and above. It holds **Edit <model label>**, linking to `project_model_update`,
and, to Admins, a Danger Zone **Delete <model label>** that opens the existing centered Bootstrap modal and POSTs to
`project_model_delete`. The delete view is unchanged: it requires Admin, resolves the model through `downstream(project)`,
removes the model, its downstream entities and their relationships in one transaction, and redirects to the models list.
Viewers and Contributors see no Actions menu.

**Stage** (ADR 0037): the detail page title carries the model's stage badge (`stage_context`), Planning until the model
has a model run and In Progress from then on, and the model list has a Stage column. The update form carries the "Mark as
Complete" checkbox. While the model is Complete the Key Non-structural and Structural fields are locked, except `name` and
`modeling_team`, while the Non-structural fields stay editable (a changed locked field gives a `conflict` row and disables Apply); reopening and editing a locked field
are two applies. Field types, the `modeling_team`, `requirements`, `expected_scenarios` and `scenario_mappings` rules, the
date rule and the confirm step for a `warning` are those of ADR 0038 (§3, §4, §5, §6). The rename warning of
`ModelUpdatePolicy` fires only while the model is In Progress.

### 8. No create form

There is no "New model" page. Models arrive through config intake ("From Config" on the run pages) because a model is
created beneath a project run, which in turn lives beneath a project, and its team link and handoffs come from the same
document. The other kinds of the series follow the same rule. Creating a model in the UI is out of scope.

### 9. Pipeline model node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` holds every kind that has an update page (`project`,
`project_run`, `team`, `model`, `model_run`, `dataset` and `task`), and every page that mounts a pipeline viewer passes
`updateUrls.model`, built from the `project_model_update` URL with the `__pk__` placeholder for the model's entity pk
(ADR 0031 §5): `project-pipeline.html` and `project-run-detail.html`. The
panel shows the structured view of a model, and its Edit button opens `project_model_update` in the drawer for a user
whose descriptor reports `can_edit`. After Apply the canvas, the panel and the node label refresh from the posted
metadata (ADR 0031 §3). The descriptor API, drawer, embed pages and `_`-key rules are those of ADR 0031. A model
selected in the run pipeline opens the same update route: the route needs the project pk and the model pk only. The
bundles under `static/bundles/` are committed production builds.

### 10. Entity name rule

`validate_metadata` and `validate_new_metadata` in `pipes/domain/helpers/entity_update.py` refuse a `name` that is a
string and blank after trimming, for every kind, with `Field 'name': must not be blank.` The name is mirrored into
`Entity.name` when an update is applied, so a blank name would leave the entity and its metadata disagreeing, whatever
the kind's schema accepts (`DatasetSchema.name` and `TaskSchema.name` have no minimum length). The check adds nothing
when the schema already reports the name (the message would repeat) and is skipped for a team, whose own rule reports a
missing name (ADR 0032 §3). A refused update writes nothing. A blank `version` or `label` is not covered: those fields
accept an empty string.

### 11. Persistence

No migration. Model metadata stays JSON on the current `EntityVersion`; the only other write is the `affiliated`
`EntityRelationship` of §5.

---

## Alternatives Considered

- **A model create form.** A model is created under a project run, with a team link and handoffs derived from the intake
  document, so the form would need a run picker and would duplicate intake. Rejected: creation stays in config intake.
- **Rewrite the team link in the model metadata, or `modeling_team` to match a team.** Edits what the user typed and
  hides a mismatch the user should see. Rejected: the metadata is stored as submitted and only the relationship follows it.
- **A React-only display on the detail page.** Needs a second island on a server-rendered page and has no
  server-side escaping or schema source. Rejected: a Python port of the view model renders the page from the same field
  tree.
- **Update routes under the nested detail routes.** Every pipeline node would need the full ancestry in the URL, which it
  does not know. Rejected: short routes keyed on the entity.
- **A hook in each view that applies an update.** Each such view would need the call and the calls could drift.
  Rejected: `apply_update` runs the hook inside its transaction.
- **Delete through the model update flow, or a model-only delete.** The delete view already cascades by design and uses a
  confirmation modal. Rejected: it stays unchanged.

---

## Consequences

- A model detail page shows every `ModelSchema` field, including assumptions, requirements, scenario mappings and `other`,
  and keeps its team, model runs, delete and breadcrumb content.
- An Editor edits a model from the Actions menu or from the pipeline drawer with the same widgets, validation and impact
  review, and a Viewer or Contributor can do neither.
- Changing `modeling_team` relinks the model to the named team in the same transaction as the metadata change; naming a
  team that does not exist leaves the model unlinked and the text intact.
- The display component and the post-apply hook map serve the model run, dataset and task pages with no new mechanism.
- A model with a team link and a `modeling_team` that name different teams can only arise from intake or from data created
  before the edit; the next change of `modeling_team` resolves it.
- A blank name is refused on every update page, so a name saved through it agrees with the metadata name.
- Models cannot be created in the UI.
- A model under IFAC uses the same schema, validator, policy and pages, with the label "Tool".

---

## Related

- ADR 0003 — User authorization (Editor to edit, Admin to delete)
- ADR 0007 — Default family kinds and hierarchy (the `model` kind and its relationships)
- ADR 0030 — Entity update (the form flow, shared module, validator map and policies model joins)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
- ADR 0032 — Project team management (the team name rule and the `affiliated` link the model rule maintains)
- ADR 0038 — Update policies (the field types, stage rules and impact severities of the model)
