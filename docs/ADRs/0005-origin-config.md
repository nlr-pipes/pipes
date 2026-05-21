# ADR 0005 — Config and Diagram Intake via Configs and Diagrams apps

**Date:** 2026-05-12
**Updated:** 2026-05-14 (revised state machine, save/submit contract, deletion rules, UI transport); 2026-05-15 (access control updated to reflect GroupMembership role model per ADR 0003); 2026-05-21 (aligned with ADR 0004 domain entity graph — targets are now `Entity` rows; `OriginRecord` and `pipes/origins` removed in favour of `ConfigRecord.entities` M2M; `DiagramRecord` two-state machine; `ConfigRecord.family` field; note trigger via `post_delete` signal on `Entity`)
**Status:** Accepted

---

## Context

PIPES users need to create domain entities by pasting TOML/JSON/YAML config file content
into the web UI or posting it via REST API. The `configs` app has a `ConfigRecord` model,
a `ConfigValidator`, and stub API/view code. This ADR formalizes the full design for config
intake: the data model, state machine, family/format selection, provenance tracking, access
control, UI/API contract, and deletion rules.

A second ingestion path (ReactFlow diagram editor) exists alongside config intake — see
ADR 0004. Both paths share the same provenance mechanism (`entities` M2M) and `note` field
defined here. `DiagramRecord` is a parallel to `ConfigRecord`, with differences noted where
the two diverge.

All target resources created by either path are `Entity` rows in `pipes/domain` (per
ADR 0004). `pipes/origins` and `OriginRecord` have been removed — provenance is tracked
directly on the source records via `entities` M2M.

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
- `DRAFT → VALIDATED` — triggered by the "Save & Validate" action when the config parses and passes `ConfigValidator`. Reverts to `DRAFT` on subsequent save if validation fails.
- `VALIDATED → DRAFT` — triggered by re-saving a record whose content no longer passes validation.
- `VALIDATED → SUBMITTED` — triggered by the Submit action. Irreversible. A `SUBMITTED` record may become deletable once all its entities have been deleted — see Section 9.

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

The family value must match a directory under `pipes/registry/<family>/`. The UI populates
the family dropdown from the available `ValidatorEntry` families registered in the database.

### 4. Save vs. Submit

#### Web UI

Two distinct actions on the creation/edit page:

- **Save & Validate**: always persists the record first, then attempts full validation via
  `ConfigValidator` for the record's family. If validation passes, status is set to
  `VALIDATED`; if it fails, status is set (or kept) as `DRAFT`. A success or warning message
  is shown to the user in either case. This is the only way to reach `VALIDATED` status
  from the UI.
- **Submit**: only enabled when the record is in `VALIDATED` status. Re-submission is blocked
  if the record is already `SUBMITTED` — update via config re-submission is deferred to a
  future ADR. Re-runs parse and validation, then within a single database transaction
  transitions the record to `SUBMITTED` and creates all target `Entity` rows. On failure,
  returns inline errors and the record remains `VALIDATED`.

The UI uses a standard Django form POST to the `ConfigRecordCreateView`. No AJAX; the view
handles both actions and redirects on success. The REST API is a separate code path used by
external clients only (see REST API section below).

#### REST API

Save and Submit are a single atomic operation. The caller posts raw config content; the API:

1. Parses the content (TOML/JSON/YAML)
2. Runs `ConfigValidator` for the specified family
3. On success: within a single database transaction, saves `ConfigRecord` as `SUBMITTED`,
   creates all target `Entity` + `EntityVersion` + `EntityRelationship` rows, and populates
   `ConfigRecord.entities` with every entity created. Returns `201`.
4. On validation failure: rejects entirely — no `ConfigRecord` is saved, returns `400` with
   `{"errors": [...]}`. The caller must fix and repost.
5. On entity creation failure: the transaction rolls back. Returns `400` with
   `{"errors": [...]}`. No partial entity state is left in the database.

The submit operation is **fully atomic**: `SUBMITTED` status is only reachable if the entire
operation — validation, `ConfigRecord` save, all entity creation, and M2M population —
succeeds as one transaction.

There is no API-only save-as-draft endpoint. Draft management is a UI concern.

#### Validate-only endpoint

A dedicated `POST /api/config/validate/` endpoint is retained for client-side pre-validation.
It parses and validates the config content without persisting anything and without creating
entities. Returns `200` on success or `400` with `{"errors": [...]}` on failure. Supports
all three formats (TOML, JSON, YAML).

### 5. Validation

All validation logic lives in `pipes/configs/validator.py` (`ConfigValidator`). Both the
UI and the REST API call the same validator. Validation errors are:

- **UI**: displayed inline below the CodeMirror editor as a list
- **API**: returned as `{"errors": [...]}` with HTTP `400`

### 6. Config File Structure and Target Entities

Config files are validated by the family-specific validator in
`pipes/registry/<family>/`. The config content describes an entity tree: a root entity and
its downstream children (phases, models, datasets, or the family's equivalent concepts).
A single config may describe multiple disconnected subgraphs — each with its own root entity.

On submission, the validator produces a tree of validated entity data. The submit path
creates:
- `Entity` + `EntityVersion(v1)` rows for each entity in the tree
- `EntityRelationship` rows for each parent → child edge
- Every created entity (root and all downstream) is added to `ConfigRecord.entities` M2M

**Append mode:** If the config identifies an existing entity (e.g. via a top-level
`entity_id` key), new child entities are appended to that entity. Append never modifies
existing child entities — it is create-only. The newly created entities are added to
`ConfigRecord.entities`. Updating existing entities via config re-submission is out of
scope and deferred to a future ADR.

**Re-submission:** Once a `ConfigRecord` is `SUBMITTED`, re-submission is blocked. The user
must create a new `ConfigRecord` for new intake.

### 7. Provenance: `ConfigRecord.entities` M2M

Provenance from a config or diagram to the entities it created is tracked directly on the
source records:

```python
class ConfigRecord(models.Model):
    ...
    entities = ManyToManyField("domain.Entity", blank=True, related_name="config_records")
```

```python
class DiagramRecord(models.Model):
    ...
    entities = ManyToManyField("domain.Entity", blank=True, related_name="diagrams")
```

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

The workspace listing at `/workspace/config/` surfaces both:
- Records the user has an explicit binding on (draft collaboration)
- Records where `entities` M2M contains an entity the user can access (post-submission
  discovery)

The minimum role required for each action:

| Action | Minimum role |
|--------|--------------|
| View `ConfigRecord` | Viewer (explicit or implied via `entities` M2M) |
| Edit `ConfigRecord` (DRAFT or VALIDATED only) | Contributor (explicit binding) |
| Delete `ConfigRecord` (DRAFT/VALIDATED, or SUBMITTED with `note` set) | Admin |
| Submit `ConfigRecord` | Editor |

### 9. Listing Pages

`ConfigRecord`s are surfaced in two places:

1. **Global workspace list** at `/workspace/config/` — shows all `ConfigRecord`s where the
   requesting user has at least `Viewer` access, via either:
   - An explicit `UserResourceBinding` or `GroupResourceBinding` on the `ConfigRecord`
   - A `ConfigRecord.entities` M2M entry pointing to an entity the user can access

2. **Entity detail page** — read-only reference listing all `ConfigRecord`s and
   `DiagramRecord`s that have this entity in their `entities` M2M.

### 10. `note` Field and Deletion Rules

#### `note` field

Both `ConfigRecord` and `DiagramRecord` carry a nullable `note` text field. The `note` field
is available for general annotations. It is written automatically when all entities linked to
the record have been deleted:

When an `Entity` is deleted, Django auto-removes it from all M2M relationships. A
`post_delete` signal on `Entity` then checks each affected `ConfigRecord` and
`DiagramRecord`: if `entities.count() == 0` after the deletion, the application writes a
deletion note (e.g. `"All ingested entities deleted on 2026-05-21"`).

#### Deletion rules

- A `DRAFT` or `VALIDATED` `ConfigRecord` may be deleted by a user with `Admin` role on
  the record.
- A `SUBMITTED` `ConfigRecord` whose `note` field is set (i.e. `entities.count() == 0` —
  all ingested entities have been deleted) may also be deleted by a user with `Admin` role.
- A `SUBMITTED` `ConfigRecord` with any entries in `entities` M2M (at least one entity
  still exists) **cannot be deleted** — the application blocks the operation regardless
  of role.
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
GET  /workspace/config/              → ConfigRecord listing
GET  /workspace/config/create/       → Create page (family selector + CodeMirror editor)
POST /workspace/config/create/save   → Save & Validate (Django form POST)
POST /workspace/config/create/submit → Submit (Django form POST)
GET  /workspace/config/<id>/         → Detail / edit page
POST /workspace/config/<id>/save     → Save & Validate existing record
POST /workspace/config/<id>/submit   → Submit existing VALIDATED record

# REST API
POST /api/config/submit/             → Save + validate + create entities (atomic)
POST /api/config/validate/           → Validate only, no persistence
GET  /api/config/                    → List ConfigRecords (authenticated)
GET  /api/config/<id>/               → Retrieve ConfigRecord (authenticated)
```

---

## Consequences

- `pipes/origins` and `OriginRecord` are removed entirely. No migration needed beyond
  dropping the `pipes_origin_records` table and removing the app from `INSTALLED_APPS`.
- `ConfigRecord` gains an `entities = ManyToManyField("domain.Entity")` field. A migration
  is required to create the through table.
- `DiagramRecord.entities` already exists (added per ADR 0004) — no migration needed there.
- `ConfigRecord` has `status` (`DRAFT` / `VALIDATED` / `SUBMITTED`), `note` (nullable text),
  `data` (raw config content), and `family` (validator family) fields.
- `DiagramRecord` has `status` (`DRAFT` / `SUBMITTED`) and `note` fields. No `VALIDATED`
  state — diagram saves write directly to the entity graph.
- `ConfigRecord` and `DiagramRecord` become full RBAC resources: `UserResourceBinding`
  auto-created on save (creator gets Admin). Shared access via `GroupResourceBinding`.
- The workspace config listing query unions explicit bindings with entity-based access via
  `ConfigRecord.entities`.
- The `post_delete` signal on `Entity` checks and writes deletion notes on affected source
  records — implementation lives in `pipes/configs/signals.py` and
  `pipes/diagrams/signals.py`.
