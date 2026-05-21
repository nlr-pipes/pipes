# ADR 0005 — Config and Diagram Intake via Configs and Diagrams apps

**Date:** 2026-05-12
**Updated:** 2026-05-14 (revised state machine, save/submit contract, deletion rules, UI transport); 2026-05-15 (access control updated to reflect GroupMembership role model per ADR 0003); 2026-05-21 (updated to align with ADR 0004 domain entity graph — targets are now `Entity` rows, not `Project`/`CatalogProject`/etc.; `OriginRecord.target_entity` direct FK; `DiagramRecord` two-state machine; `ConfigRecord.family` field; note trigger via SET_NULL; `unique_together` removed from `OriginRecord`)
**Status:** Accepted

---

## Context

PIPES users need to create domain entities by pasting TOML/JSON/YAML config file content
into the web UI or posting it via REST API. The `configs` app has a `ConfigRecord` model,
a `ConfigValidator`, and stub API/view code. This ADR formalizes the full design for config
intake: the data model, state machine, family/format selection, provenance tracking, access
control, UI/API contract, and deletion rules.

A second ingestion path (ReactFlow diagram editor) exists alongside config intake — see
ADR 0004. Both paths share the same provenance mechanism (`OriginRecord`) and `note` field
defined here. `DiagramRecord` is a parallel to `ConfigRecord`, with differences noted where
the two diverge.

All target resources created by either path are now `Entity` rows in `pipes/domain` (per
ADR 0004). `Project`, `CatalogProject`, `CatalogModel`, and `CatalogDataset` as submission
targets no longer exist — they have been unified into the generic entity graph.

---

## Decision

### 1. `ConfigRecord` State Machine

`ConfigRecord` has a `status` field with three states:

| Status | Meaning |
|--------|---------|
| `DRAFT` | Saved but not yet validated. Editable and deletable. |
| `VALIDATED` | Saved and passed full validation. Editable and deletable. Submit is enabled only from this state. |
| `SUBMITTED` | Submitted and all target entities created. Immutable — cannot be edited or deleted while an associated `Entity` exists. |

Default status on creation: `DRAFT`.

Transitions:
- `DRAFT → VALIDATED` — triggered by the "Save & Validate" action when the config parses and passes `ConfigValidator`. Reverts to `DRAFT` on subsequent save if validation fails.
- `VALIDATED → DRAFT` — triggered by re-saving a record whose content no longer passes validation.
- `VALIDATED → SUBMITTED` — triggered by the Submit action. Irreversible. A `SUBMITTED` record may become deletable if its target entity is later deleted — see Section 9.

`DiagramRecord` uses a simpler two-state machine:

| Status | Meaning |
|--------|---------|
| `DRAFT` | Active diagram — editable. Entities are created/updated on each save. |
| `SUBMITTED` | Diagram has been linked to at least one `Entity` via `OriginRecord`. Still editable. |

There is no `VALIDATED` state for `DiagramRecord` — diagram saves write to the entity graph
directly rather than going through a validate-then-submit flow.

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
3. On success: within a single database transaction, saves `ConfigRecord` as `SUBMITTED` and
   creates all target `Entity` + `EntityVersion` + `EntityRelationship` rows. Returns `201`.
4. On validation failure: rejects entirely — no `ConfigRecord` is saved, returns `400` with
   `{"errors": [...]}`. The caller must fix and repost.
5. On entity creation failure: the transaction rolls back. Returns `400` with
   `{"errors": [...]}`. No partial entity state is left in the database.

The submit operation is **fully atomic**: `SUBMITTED` status is only reachable if the entire
operation — validation, `ConfigRecord` save, and all target entity creation — succeeds as
one transaction.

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

On submission, the validator produces a tree of validated entity data. The submit path
creates:
- `Entity` + `EntityVersion(v1)` rows for each entity in the tree
- `EntityRelationship` rows for each parent → child edge
- An `OriginRecord` linking the `ConfigRecord` to the root `Entity` only —
  downstream entities are discoverable via `EntityRelationship` traversal from the root

**Append mode:** If the config identifies an existing root entity (e.g. via a top-level
`entity_id` key), new child entities are appended to that root. Append never modifies
existing child entities — it is create-only. Updating existing entities via config
re-submission is out of scope and deferred to a future ADR.

**Re-submission:** Once a `ConfigRecord` is `SUBMITTED`, re-submission is blocked. The user
must create a new `ConfigRecord` for new intake.

### 7. Provenance: `OriginRecord` in `pipes/origins`

#### Motivation

`OriginRecord` in `pipes/origins` tracks provenance generically on both source and target
sides. This generalises provenance to cover:

- `ConfigRecord → Entity` (any root entity, any family/kind)
- `DiagramRecord → Entity` (root entity of a diagram)
- Any future ingestion source → any future target

#### `OriginRecord` model

```
OriginRecord
  # Source — the artifact that was ingested
  source_content_type   FK → ContentType
  source_object_id      PositiveIntegerField
  source                GenericForeignKey('source_content_type', 'source_object_id')

  # Target — the root Entity created by the intake
  target_entity         FK → domain.Entity (SET_NULL, nullable)

  # Legacy target fields — kept additive for backwards compatibility
  target_content_type   FK → ContentType (nullable)
  target_object_id      PositiveIntegerField (nullable)
  target                GenericForeignKey('target_content_type', 'target_object_id')

  # Audit
  created_at   DateTimeField (auto_now_add)
  created_by   FK → User (nullable)

  indexes: source_content_type + source_object_id, target_content_type + target_object_id
```

`target_entity` uses `SET_NULL` — when an `Entity` is deleted, the `OriginRecord` is
retained with `target_entity=None`. The source record remains as a historical artifact.

There is no database `unique_together` on the target side. One-origin-per-entity is enforced
at application level during submit: the submit path checks that no `OriginRecord` already
points to the root entity before creating a new one.

#### Key queries

```python
# "What created this entity?"
OriginRecord.objects.filter(target_entity=entity).first()

# "What did this config record create?"
OriginRecord.objects.filter(
    source_content_type=ct_config, source_object_id=config_record.pk
)

# "What entities came from config #42?" (downstream via entity graph)
from pipes.domain.queries import downstream
origin = OriginRecord.objects.get(
    source_content_type=ct_config, source_object_id=42
)
if origin.target_entity:
    all_entities = downstream(origin.target_entity) | Entity.objects.filter(pk=origin.target_entity.pk)
```

Provenance is tracked at the root entity only. Downstream entities (phases, models, etc.)
are discoverable from the root via `EntityRelationship` traversal — no separate
`OriginRecord` per downstream entity.

An `Entity` created manually (without config or diagram) has no `OriginRecord`.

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

2. **Post-submission** — once a source record is linked to an `Entity` via `OriginRecord`,
   any user with at least `Viewer` access to that entity (or any ancestor entity, via
   `ancestors_with_bindings` CTE traversal) automatically has implied `Viewer` access to
   the originating source record. No additional explicit binding on the source record is
   required.

The workspace listing at `/workspace/config/` surfaces both:
- Records the user has an explicit binding on (draft collaboration)
- Records linked via `OriginRecord` to an entity the user can access (post-submission discovery)

The minimum role required for each action:

| Action | Minimum role |
|--------|--------------|
| View `ConfigRecord` | Viewer (explicit or implied via `OriginRecord`) |
| Edit `ConfigRecord` (DRAFT or VALIDATED only) | Contributor (explicit binding) |
| Delete `ConfigRecord` (DRAFT/VALIDATED, or SUBMITTED with `note` set) | Admin |
| Submit `ConfigRecord` | Editor |

### 9. Listing Pages

`ConfigRecord`s are surfaced in two places:

1. **Global workspace list** at `/workspace/config/` — shows all `ConfigRecord`s where the
   requesting user has at least `Viewer` access, via either:
   - An explicit `UserResourceBinding` or `GroupResourceBinding` on the `ConfigRecord`
   - An `OriginRecord` linking the `ConfigRecord` to an entity the user can access

2. **Entity detail page** — read-only reference showing the `OriginRecord` that links a
   `ConfigRecord` (or `DiagramRecord`) to the entity, if one exists.

### 10. `note` Field and Deletion Rules

#### `note` field

Both `ConfigRecord` and `DiagramRecord` carry a nullable `note` text field. The `note` field
is available for general annotations. It is written automatically when a target entity created
by the record is deleted:

When an `Entity` is deleted, `OriginRecord.target_entity` is set to `None` via `SET_NULL`.
The application listens for this transition (via a `post_save` signal on `OriginRecord`, or
a `post_delete` signal on `Entity`) and writes the deletion note to the source record
(e.g. `"Ingested entity 'My Project' (kind=project) deleted on 2026-05-21"`).

If a source record has multiple `OriginRecord` rows (e.g. append-mode submission creating
multiple roots) and only some targets are deleted, the note is written only when the last
`target_entity` is nulled out (i.e. all `OriginRecord` rows for this source have
`target_entity=None`).

#### Deletion rules

- A `DRAFT` or `VALIDATED` `ConfigRecord` may be deleted by a user with `Admin` role on
  the record.
- A `SUBMITTED` `ConfigRecord` whose `note` field is set (i.e. all ingested target entities
  have been deleted and the `OriginRecord.target_entity` fields are all `None`) may also be
  deleted by a user with `Admin` role.
- A `SUBMITTED` `ConfigRecord` with any `OriginRecord.target_entity` still set (pointing to
  an existing `Entity`) **cannot be deleted** — the application blocks the operation
  regardless of role.
- Deleting an `Entity` does **not** cascade to delete its originating `ConfigRecord`. The
  `OriginRecord.target_entity` is nulled (SET_NULL); the `ConfigRecord` is retained as a
  historical artifact until explicitly deleted per the rules above.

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

- `OriginRecord` lives in `pipes/origins`, tracking provenance from source records to the
  root `Entity` created. `OriginRecord.target_entity` is a direct FK to `domain.Entity`
  with `SET_NULL` — entity deletion nulls the field, not deletes the row.
- `ConfigRecord` has `status` (`DRAFT` / `VALIDATED` / `SUBMITTED`), `note` (nullable text),
  `data` (raw config content), and `family` (validator family) fields.
- `DiagramRecord` has `status` (`DRAFT` / `SUBMITTED`) and `note` fields. No `VALIDATED`
  state — diagram saves write directly to the entity graph.
- `ConfigRecord` and `DiagramRecord` become full RBAC resources: `UserResourceBinding`
  auto-created on save (creator gets Admin). Shared access via `GroupResourceBinding`.
- The workspace config listing query unions explicit bindings with inferred access via
  `OriginRecord`.
- Submission targets are `Entity` rows (via `pipes/domain`), not `Project`,
  `CatalogProject`, `CatalogModel`, or `CatalogDataset` — those apps have been removed.
- The `unique_together` constraint on `OriginRecord` target is enforced at application level,
  not by a database constraint.
