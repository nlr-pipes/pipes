# ADR 0005 — Config and Diagram Intake

**Date:** 2026-05-12
**Updated:** 2026-05-14, 2026-05-15, 2026-05-21, 2026-06-09, 2026-06-11, 2026-06-15, 2026-06-18, 2026-06-23, 2026-07-02, 2026-07-31, 2026-08-03, 2026-11-05, 2026-11-06
**Status:** Accepted

---

## Context

PIPES users need to create domain entities by pasting TOML/JSON/YAML config file content
into the web UI or posting it via REST API. The `config` app has a `ConfigRecord` model,
a `ConfigValidator`, and stub API/view code. This ADR formalizes the full design for config
intake: the data model, state machine, family/format selection, provenance tracking, access
control, UI/API contract, and deletion rules.

A second ingestion path (ReactFlow diagram editor) exists alongside config intake — see
ADR 0004. Both paths share the same provenance mechanism (`entities` M2M) and `note` field
defined here. `DiagramRecord` is a parallel to `ConfigRecord`, with differences noted where
the two diverge.

All target resources created by either path are `Entity` rows in `pipes/domain` (per
ADR 0004). Provenance is tracked directly on the source records via the `entities` M2M field.

---

## Decision

### 1. `ConfigRecord` State Machine

`ConfigRecord` has a `status` field with three states:

| Status | Meaning |
|--------|---------|
| `DRAFT` | Saved but not yet validated. Editable and deletable. |
| `VALIDATED` | Saved and passed full validation. Editable and deletable. Submit is enabled only from this state. |
| `SUBMITTED` | Submitted and all target entities created. Immutable — cannot be edited or deleted while any entity in `entities` M2M exists. |

Default status on creation: `DRAFT`.

Transitions:
- `DRAFT → VALIDATED` — triggered by the `validate` action when the config parses and passes the family validator. Reverts to `DRAFT` on subsequent save if validation fails.
- `VALIDATED → DRAFT` — triggered by re-saving a record whose content no longer passes validation.
- `VALIDATED → SUBMITTED` — triggered by the Submit action. Irreversible. A `SUBMITTED` record may become deletable once all its entities have been deleted — see Section 10.

`DiagramRecord` uses a simpler two-state machine:

| Status | Meaning |
|--------|---------|
| `DRAFT` | Active diagram — editable. Entities are created/updated on each save. |
| `SUBMITTED` | Diagram has been saved and has at least one entity in `entities` M2M. Still editable. |

There is no `VALIDATED` state for `DiagramRecord` — diagram saves write to the entity
graph directly rather than going through a validate-then-submit flow.

### 2. Format Support

`ConfigRecord` supports three formats, selectable in both the UI and API:

| Format | UI CodeMirror mode | API |
|--------|--------------------|-----|
| TOML | TOML syntax highlighting | ✅ |
| JSON | JSON syntax highlighting | ✅ |
| YAML | YAML syntax highlighting | ✅ |

The UI creation/edit page includes a format selector dropdown. Changing the format switches
CodeMirror's syntax highlighting mode accordingly.

### 3. Family Selection

`ConfigRecord.family` is selected by the user in the UI when creating a new `ConfigRecord`
(e.g. `"default"`, `"ifac"`). It is stored on the record and determines which family's
schema and validator are used when the config is saved and submitted. This field mirrors
`DiagramRecord.family`.

The family value must match an active `Family` row in the database (synced from
`pipes/family/registry.json` via the `sync_families` command). The UI
populates the family dropdown from active `Family` rows.

### 4. Save vs. Submit

#### Web UI

Three distinct actions on the creation/edit page:

- **Save**: persists the record without running validation. Status remains `DRAFT` (or stays at its current state). No validation errors shown.
- **Validate**: persists the record first, then attempts full validation via the family's validator
  (loaded via `get_validator_class(family)` from `pipes/family/utils.py`). If validation passes,
  status is set to `VALIDATED`; if it fails, status is set (or kept) as `DRAFT`. A success or
  warning message is shown in either case. This is the only way to reach `VALIDATED` status from the UI.
- **Submit**: only enabled when the record is in `VALIDATED` status. Re-submission is blocked
  if the record is already `SUBMITTED` — update via config re-submission is deferred to a
  future ADR. Re-runs parse and validation, then within a single database transaction
  transitions the record to `SUBMITTED` and creates all target `Entity` rows. On success,
  **redirects directly to the new project's overview page** (`/project/<pk>/overview/`).
  On failure, returns inline errors and the record remains `VALIDATED`.

Role gates are enforced in the UI: a user with `Viewer` role sees all fields read-only (Name field disabled, Format tiles disabled, Replace-with-file disabled, CodeMirror `readOnly:true`) and Save/Validate/Submit buttons are disabled. `Contributor+` can edit and save. The backend POST guard remains at `min_level=2` (Contributor).

The UI uses two separate views:

- **`ConfigRecordCreateView`** (`GET/POST /myproject/configs/create/`) — minimal create-only form. Accepts name, format, optional content, and optional context params `?anchor=<entity_pk>&kind=<kind>`. On POST, creates a `ConfigRecord` with `status=DRAFT`, stores `anchor` FK and `context_kind` on the record, and redirects to `ConfigRecordUpdateView` with `?kind=<context_kind>` appended to the URL. No validation or submission happens here.
- **`ConfigRecordUpdateView`** (`GET/POST /myproject/configs/<id>/`) — full editor for an existing record. Resolves `context_kind` from `record.context_kind` (authoritative, stored at create time), falling back to GET/POST params. Handles `action=save` (plain save), `action=validate` (validate/draft), and `action=submit` (entity creation). The validator receives `kind=context_kind` and `context={'project': anchor.metadata}` for non-project kinds. Requires at least `Contributor` role for save, validate, and submit. Returns 403 if the user lacks access (IDOR guard via `user_has_role_on_object`).

**Context-aware intake:** When a user clicks "+ From Config" on a sub-entity page, the URL includes `?anchor=<entity_pk>&kind=<child_kind>`. The create view validates anchor access by walking up the entity hierarchy (model → project_run → project) since child entities have no direct `UserResourceBinding` — only the root project does. `context_kind` and `anchor` are stored on the record at create time. The update view shows a context banner with the full ancestry path and dispatches the correct validator. Supported intake paths:

| `context_kind` | Anchor | Config data key | Validator context | Created entities | Relationship label | Redirect |
|---|---|---|---|---|---|---|
| `project_run` | project | `[[project_runs]]` | `context['project']` | project_run + model | `runs` / `requires` | project run listing |
| `model` | project_run | `[[models]]` (flat list) | `context['project_run']` | model | `requires` | model listing |
| `model_run` | model | `[[model_runs]]` | `context['model']` | model_run | `performs` | model detail page |
| `dataset` | model_run | `[[datasets]]` (flat list) | `context['model_run']` | dataset | `produced` | model detail page |
| `catalog_model` | none | `[[catalog_models]]` | none | catalog_model master entity (no CatalogItem) | none | `/catalog/` |
| `catalog_dataset` | none | `[[catalog_datasets]]` | none | catalog_dataset master entity (no CatalogItem) | none | `/catalog/` |

`ConfigRecord.effective_context_kind` is a model property that returns `context_kind` if set, or infers it from `anchor.kind` for legacy records (e.g. model anchor → `model_run`). Used in the config listing URL to ensure `?kind=` is always present.

The redirect URL includes both `?kind=<context_kind>&anchor=<anchor_pk>` for full bookmarkability. The config update banner shows the full ancestry path via `_anchor_ancestors()` helper (walks up `requires`/`runs` relationships to root).

No AJAX; both views use standard Django form POST and redirect on success. The REST API is a separate code path used by external clients only (see REST API section below).

#### Config Record Update Page — Actions and Note

**Catalog context panel:** When `context_kind` is `catalog_model` or `catalog_dataset`, the config context panel shows "Config for Catalog Models" / "Config for Catalog Datasets" with the message "This config will submit one or more catalog models/datasets to the catalog. No project context is needed — catalog entries are standalone." The submit button label changes to "Submit to Catalog".

The config record update page header shows:

- **← Back** button (`history.back()`, fallback to `myproject_config_record_list`) — always visible, leftmost.
- **Go to [Project]** button (shown when `linked_entity` exists; links to project overview; uses `kind_labels_singular.project` for family-aware label)
- **Actions dropdown** with sections:
  - **Danger Zone** — Delete Config (non-SUBMITTED records only; opens delete modal)

The **Collaborators** section (below the config form) has an **"Access" button** in its heading (Admin only) that opens the collaborators modal directly — consistent with the CatalogDetailView pattern.

`linked_entity` is resolved as `record.entities.filter(kind='project').first()` — always the project entity, not an arbitrary first entity.

When a project has been deleted, `ConfigRecord.note` is set by the `pre_delete` signal. The
page shows a dismissible warning banner: **"Project deleted: \<note\>"**. The Go to Project
action disappears automatically since `linked_entity` is `None`.

#### REST API

Save and Submit are a single atomic operation. The caller posts raw config content; the API:

1. Parses the content (TOML/JSON/YAML)
2. Runs the family validator (loaded via `get_validator_class(family)`)
3. On success: within a single database transaction, saves `ConfigRecord` as `SUBMITTED`,
   creates all target `Entity` + `EntityVersion` + `EntityRelationship` rows, populates
   `ConfigRecord.entities` with every entity created, and creates `CatalogEntry` records if
   `ConfigRecord.is_catalog` is `True`. Returns `201`.
4. On validation failure: rejects entirely — no `ConfigRecord` is saved, returns `400` with
   `{"errors": [...]}`. The caller must fix and repost.
5. On entity creation failure: the transaction rolls back. Returns `400` with
   `{"errors": [...]}`. No partial entity state is left in the database.

The submit operation is **fully atomic**: `SUBMITTED` status is only reachable if the entire
operation — validation, `ConfigRecord` save, all entity creation, and M2M population —
succeeds as one transaction.

**Catalog ingestion via API:** The `POST /api/config/submit/` endpoint accepts `kind` (default `project`) and `family` (default `default`) params. When `kind` is `catalog_model` or `catalog_dataset`, the API skips the project hierarchy entirely — it validates the flat array, creates a master `Entity` + `EntityVersion` v1 + submitter Admin binding per item within one transaction (no `CatalogItem`; a catalog Admin adds masters to catalogs later, ADR 0029 §4), and returns `{"config_id": ..., "entities": [<entity pks>], "message": "..."}` with `201`. A `catalog` field in the request is rejected with `400 {"error": "catalog_param_removed", ...}`. The shared `_ingest_catalog_items()` helper in `ConfigRecordUpdateView` is used by both the web view and the API.

There is no API-only save-as-draft endpoint. Draft management is a UI concern.

#### Validate-only endpoint

A dedicated `POST /api/config/validate/` endpoint is retained for client-side pre-validation.
It parses and validates the config content without persisting anything and without creating
entities. Returns `200` on success or `400` with `{"errors": [...]}` on failure. Supports
all three formats (TOML, JSON, YAML).

### 5. Validation

All validation logic lives in the family's validator class under
`pipes/family/contrib/<family>/validators/`. The validator class is loaded dynamically via
`get_validator_class(family)` in `pipes/family/utils.py`. Both the UI and the REST API call
the same validator. Validation errors are:

- **UI**: displayed inline below the CodeMirror editor as a list
- **API**: returned as `{"errors": [...]}` with HTTP `400`

### 6. Config File Structure and Target Entities

A single config file (TOML/JSON/YAML) describes a full project hierarchy in one document.
The `default` family config has four top-level sections:

| Section | Kind created | Notes |
|---------|-------------|-------|
| `[project]` | `project` | Root entity; required |
| `[[project_runs]]` | `project_run` | Zero or more; each may contain nested `[[project_runs.models]]` |
| `[[project_runs.models]]` | `model` | Nested inside each project run |
| `[[teams]]` | `team` | Zero or more; top-level, not nested under runs |

On submission, `DefaultValidator` validates the full file in hierarchy order (see ADR 0008).
The submit path creates one `Entity` + `EntityVersion(v1)` per validated kind instance:

- One `project` entity (root — receives `UserResourceBinding` and optional `CatalogEntry`)
- One `project_run` entity per `[[project_runs]]` entry
- One `model` entity per `[[project_runs.models]]` entry (flat list across all runs)
- One `team` entity per `[[teams]]` entry

Every created entity is added to `ConfigRecord.entities` M2M. The total entity count is
displayed in the success message.

**Append mode:** If the config identifies an existing entity (e.g. via a top-level
`entity_id` key), new child entities are appended to that entity. Append never modifies
existing child entities — it is create-only. The newly created entities are added to
`ConfigRecord.entities`. Updating existing entities via config re-submission is out of
scope and deferred to a future ADR.

**Re-submission:** Once a `ConfigRecord` is `SUBMITTED`, re-submission is blocked. The user
must create a new `ConfigRecord` for new intake.

### 7. Provenance: `ConfigRecord.entities` M2M and `anchor` FK

Provenance from a config or diagram to the entities it created is tracked directly on the
source records:

```python
class ConfigRecord(models.Model):
    ...
    anchor = models.ForeignKey(
        'domain.Entity',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='configs',
    )
    view = models.CharField(max_length=50, null=True, blank=True, default=None)
    context_kind = models.CharField(max_length=50, null=True, blank=True, default=None)
    # The entity kind this config targets (e.g. 'project_run'). Null = project-level.
    entities = ManyToManyField("domain.Entity", blank=True, related_name="config_records")

    class Meta:
        unique_together = [('anchor', 'view')]
```

```python
class DiagramRecord(models.Model):
    ...
    anchor = models.ForeignKey(
        'domain.Entity',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='anchored_diagrams',
    )
    view = models.CharField(max_length=50, null=True, blank=True, default=None)
    entities = ManyToManyField("domain.Entity", blank=True, related_name="diagrams")

    class Meta:
        unique_together = [('anchor', 'view')]
```

**`anchor`** is the parent entity this record is scoped to — set automatically at submit
time, never by the user:

| Config type | `anchor` set to | `view` |
|---|---|---|
| Founding config (creates project) | created project entity | `'primary'` |
| Appending config (adds runs/models/etc to existing entity) | targeted parent entity | `None` |

`anchor` is `null` during DRAFT — the entity may not exist yet for founding configs.

`view` is a system-set string that discriminates multiple records under the same anchor.
`unique_together = [('anchor', 'view')]` enforces uniqueness per anchor+view pair.
`view=None` is allowed for multiple appending configs targeting the same entity — PostgreSQL
treats `NULL != NULL` in unique constraints, so unlimited `null` values are permitted.

**`entities` M2M** tracks all entities created by the submission — root and all downstream.
This is provenance, not scope.

`ConfigRecord.entities` contains **all** entities created by the submission — root and all
downstream. This differs from `DiagramRecord.entities`, which contains all entities currently
on the canvas (a canvas scope, not a creation record).

Key queries:

```python
# "What entities did this config create?"
config_record.entities.all()

# "Which configs reference this entity?"
entity.config_records.all()

# "Which diagrams show this entity?"
entity.diagrams.all()

# "The founding config for this entity"
entity.configs.get(view='primary')

# "All appending configs targeting this entity"
entity.configs.filter(view=None)

# "The canonical pipeline diagram for this entity"
entity.anchored_diagrams.get(view='pipeline')

# "What downstream entities came from config #42?"
from pipes.domain.queries import downstream
entity_ids = ConfigRecord.objects.get(pk=42).entities.values_list('id', flat=True)
# downstream() from any root in entity_ids gives the full subgraph
```

An `Entity` created manually (without config or diagram) has no entry in any
`ConfigRecord.entities` or `DiagramRecord.entities`.

### 8. Access Control

`ConfigRecord` and `DiagramRecord` are full RBAC resources per ADR 0003. On record creation:

- A `UserResourceBinding` is auto-created giving `created_by` the `Admin` role on the record.
- Shared access is granted via `GroupResourceBinding` — `UserResourceBinding` is for
  auto-binding only and is not exposed in the UI.

Effective role resolution follows ADR 0003 (highest role wins across `UserResourceBinding`
and `GroupMembership` roles for groups bound via `GroupResourceBinding`).

#### Two-phase access model

Access to a source record follows two distinct phases:

1. **Draft stage** — access is governed entirely by explicit `UserResourceBinding` /
   `GroupResourceBinding` on the `ConfigRecord` or `DiagramRecord` itself. This allows
   controlled collaboration before any entity exists.

2. **Post-submission** — once a `ConfigRecord` has entries in `entities` M2M, any user with
   at least `Viewer` access to any of those entities (or any ancestor entity, via
   `ancestors_with_bindings` CTE traversal) automatically has implied `Viewer` access to
   the `ConfigRecord`. No additional explicit binding on the source record is required.

The myproject listing at `/myproject/config/` surfaces both:
- Records the user has an explicit binding on (draft collaboration)
- Records where `entities` M2M contains an entity the user can access (post-submission
  discovery)

The minimum role required for each action:

| Action | Minimum role |
|--------|--------------|
| View `ConfigRecord` | Viewer (explicit or implied via `entities` M2M) |
| Edit `ConfigRecord` (DRAFT or VALIDATED only) | Contributor |
| Save / Validate `ConfigRecord` | Contributor |
| Submit `ConfigRecord` (create entities / catalog items) | Contributor |
| Delete `ConfigRecord` (DRAFT/VALIDATED, or SUBMITTED with `note` set) | Admin |

`Viewer` role is enforced in the UI: Name field, Format tiles, Replace-with-file, and the CodeMirror editor are all rendered read-only; Save, Validate, and Submit buttons are disabled. The backend still rejects POST requests below `min_level=2`.

### 9. Listing Pages and `is_catalog`

`ConfigRecord.is_catalog` (Boolean, default `False`) is set at creation time based on
which section of the UI the user is in (myproject vs. catalog). It is never derived from
config content.

`ConfigRecord`s are surfaced in two places:

1. **MyProject config list** at `/myproject/config/` — shows `ConfigRecord`s where:
   - `is_catalog=False`, AND
   - The requesting user has an explicit `UserResourceBinding` on the `ConfigRecord`, **OR** is a member of any `AccessGroup` that has a `GroupResourceBinding` on the `ConfigRecord` (both are OR-combined). Superusers see all records.

2. **Catalog config list** at `/catalog/config/` — shows `ConfigRecord`s where:
   - `is_catalog=True`, AND
   - The requesting user has an explicit `UserResourceBinding` on the `ConfigRecord`, **OR** is a member of any `AccessGroup` that has a `GroupResourceBinding` on the `ConfigRecord`. Superusers see all records.

3. **Entity detail page** — read-only reference listing all `ConfigRecord`s and
   `DiagramRecord`s that have this entity in their `entities` M2M.

### 10. `note` Field and Deletion Rules

#### `note` field

Both `ConfigRecord` and `DiagramRecord` carry a nullable `note` text field. The `note` field
is available for general annotations. It is written automatically when all entities linked to
the record have been deleted.

A `pre_delete` signal on `Entity` fires before Django clears the M2M relationships. For each
`SUBMITTED` source record that has this entity as its last entry (`entities.count() == 1`),
the signal writes a deletion note (e.g. `"All ingested entities deleted on 2026-05-22"`).
Implementation lives in `pipes/config/signals.py` (`handle_entity_pre_delete_for_configs`)
and `pipes/diagram/signals.py` (`handle_entity_pre_delete_for_diagrams`), registered in
each app's `AppConfig.ready()`.

#### Deletion rules

- A `DRAFT` or `VALIDATED` `ConfigRecord` may be deleted by a user with `Admin` role on
  the record.
- A `SUBMITTED` `ConfigRecord` whose `note` field is set (i.e. all ingested entities have
  been deleted) may also be deleted by a user with `Admin` role.
- A `SUBMITTED` `ConfigRecord` with any entries in `entities` M2M (at least one entity
  still exists) **cannot be deleted** — the application blocks the operation via a
  `pre_delete` signal regardless of role.
- Deleting an `Entity` does **not** cascade to delete its originating `ConfigRecord`. The
  M2M entry is cleared automatically; the `ConfigRecord` is retained as a historical
  artifact until explicitly deleted per the rules above.

The same rules apply to `DiagramRecord`.

### 11. Authentication for API

REST API calls require authentication. Users authenticate via:

- **Session cookie** (UI calls — CSRF token in request header)
- **DRF Token** (external API clients — token obtained from `/account/token/`)

Unauthenticated requests return `401`.

---

## URL Structure

```
# Web UI
GET  /myproject/configs/             → ConfigRecord listing (ConfigRecordListView)
GET  /myproject/configs/create/      → Create page — name/format/content only (ConfigRecordCreateView)
POST /myproject/configs/create/      → Create ConfigRecord, redirect to update view
GET  /myproject/configs/<id>/        → Update page — full editor (ConfigRecordUpdateView)
POST /myproject/configs/<id>/        → Save (action=save), Validate (action=validate), or Submit (action=submit)
```

There is no standalone catalog-section config list/create/update route — config creation and
editing for catalog-bound records (`catalog_model`/`catalog_dataset` context kinds) goes through
the same `myproject_config_record_create`/`_update` routes above, via `?kind=catalog_model` or
`?kind=catalog_dataset`. The catalog model/dataset list pages (`/catalog/models/`,
`/catalog/datasets/`) surface these records inline in a "Configs in Flight" section rather than
linking to a separate catalog-section page (ADR 0026).

```

# REST API
POST /api/config/submit/             → Save + validate + create entities (atomic)
POST /api/config/validate/           → Validate only, no persistence
```

---

## Consequences

- `ConfigRecord` has an `entities = ManyToManyField("domain.Entity")` field tracking all
  entities created by submission.
- `DiagramRecord.entities` M2M tracks all entities currently on the canvas.
- Both `ConfigRecord` and `DiagramRecord` have `anchor = ForeignKey(Entity)` and
  `view = CharField(null=True)` with `unique_together = [('anchor', 'view')]`.
  `anchor` is the parent entity the record is scoped to, set at create time by application
  code. `view` discriminates multiple records under the same anchor — `None` allows
  unlimited appending configs/diagrams per anchor (PostgreSQL NULL uniqueness).
- `ConfigRecord.context_kind` (nullable CharField) stores the target entity kind at create time
  (e.g. `'project_run'`, `'model_run'`). `None` means project-level intake. The update view trusts
  this field directly (no re-validation). `ConfigRecord.effective_context_kind` property returns
  `context_kind` if set, or infers from `anchor.kind` for legacy records (project anchor → `project_run`,
  model anchor → `model_run`, etc.).
- `ConfigRecordCreateView` accepts `?anchor=<pk>&kind=<kind>` GET params; stores `anchor` FK
  and `context_kind` on the new record; appends `?kind=<context_kind>` to the redirect URL.
- `ConfigRecordUpdateView` resolves context from `record.context_kind` → POST/GET fallback;
  passes `kind=context_kind` and `context={'project': anchor.metadata}` to the validator;
  handles `action=save` (plain save, no validation), `action=validate` (validate/draft), and `action=submit` (entity creation);
  `project_run` submit creates runs + models linked to anchor project and redirects to run listing.
- `DefaultValidator` accepts optional `context` dict param; dispatches on `kind='project_run'`
  (validates without `[project]` section, uses `context['project']` for date containment).
- `ConfigRecord` has `status` (`DRAFT` / `VALIDATED` / `SUBMITTED`), `note` (nullable text),
  `data` (raw config content), `family` (validator family), `context_kind`, and `is_catalog` (Boolean) fields.
- `is_catalog` is set at creation time from the URL context (myproject vs. catalog section).
  It is never modified after creation.
- `DiagramRecord` has `status` (`DRAFT` / `SUBMITTED`) and `note` fields. No `VALIDATED`
  state — diagram saves write directly to the entity graph.
- `ConfigRecord` and `DiagramRecord` are full RBAC resources: `UserResourceBinding`
  auto-created on save (creator gets Admin). Shared access via `GroupResourceBinding`.
- The config listing query (`ConfigRecordListView.get_queryset()`) filters by `is_catalog` and combines `UserResourceBinding` (direct) with `GroupResourceBinding` (via user's `GroupMembership`) using OR for non-superusers. Superusers see all records. Entity-based access inference is not applied to the config listing.
- When `context_kind` is `catalog_model` or `catalog_dataset`, submit creates one `Entity` + `EntityVersion` + `CatalogItem` per validated item. No anchor, no hierarchy, no relationships. Each entity receives a `UserResourceBinding` (Admin) for the submitting user so private entries appear in the catalog view. The `_ingest_catalog_items()` helper in `ConfigRecordUpdateView` is shared by both the web submit path and `ConfigSubmitAPI`.
- When `is_catalog=True` and submit succeeds for a project-kind config, a `CatalogItem` is created for the root `project` entity only.
- The `pre_delete` signal on `Entity` checks and writes deletion notes on affected source
  records — implementation in `pipes/config/signals.py` and `pipes/diagram/signals.py`.
- **Comments system:** `ConfigCommentAddView` / `ConfigCommentEditView` / `ConfigCommentDeleteView` at `/configs/<pk>/comments/add/`, `/configs/comments/<pk>/edit/`, `/configs/comments/<pk>/delete/`; all three require `HX-Request`, re-render the full `comments/_panel.html` panel partial (shared with catalog) with `hx-swap="outerHTML"` on `#comments-panel`; `Comment.content` max 2000 chars (view-enforced, not model-level); `Comment.updated_at` nullable — set only on actual content change; Viewer role locked out of add and edit; edit is author-only + Contributor+; delete is author-or-Admin (backend) / superuser-only (UI); over-length inline error preserves draft; `comment_error` / `comment_draft` for add errors, `comment_error` / `edit_draft` / `editing_pk` (int) for edit errors; CodeMirror quote popup (mouseup + 400 ms) fills the new-comment textarea; `· edited` marker with tooltip on `comment.updated_at`; blockquote `> ` lines rendered as styled blocks by `renderCommentBodies()` in `comments.js`; `comments.js` re-inits on `htmx:afterSettle`; `comments.css` loaded per page.
- **Collaborators panel:** The table has a "Name" column showing `get_full_name` (fallback to email) plus an "Org: <name>" sub-line (fallback "—"). The manage modal has a Full Name column and an Organization column (fallback "—"). `collaborators_context` uses `select_related('user__profile__organization')`. The collaborators modal uses `modal-xl` size.
- **AI assistant `search_config_records` tool:** Access is checked via `UserResourceBinding` and `GroupResourceBinding` on the `ConfigRecord` itself (consistent with `ConfigRecordListView`).
