# ADR 0004 — Config Intake via ConfigLoader

**Date:** 2026-05-12
**Updated:** 2026-05-14 (revised state machine, save/submit contract, deletion rules, UI transport); 2026-05-15 (access control updated to reflect GroupMembership role model per ADR 0003)
**Status:** Accepted

---

## Context

PIPES users need to create projects and catalog entries by pasting TOML/JSON/YAML config file
content into the web UI or posting it via REST API. The `configloader` app already has a
`ConfigRecord` model, a `ConfigValidator`, and stub API/view code. This ADR formalizes the
full design for config intake: the data model, state machine, provenance tracking, access
control, UI/API contract, and deletion rules.

A second ingestion path (ReactFlow diagram editor) exists alongside config intake — see ADR 0001.
Both paths share the same provenance mechanism, state machine, RBAC model, and `note` field
defined here. `DiagramRecord` is a full parallel to `ConfigRecord` in every respect covered by
this ADR.

---

## Decision

### 1. `ConfigRecord` State Machine

`ConfigRecord` has a `status` field with three states:

| Status | Meaning |
|--------|---------|
| `DRAFT` | Saved but not yet validated. Editable and deletable. |
| `VALIDATED` | Saved and passed full validation. Editable and deletable. Submit is enabled only from this state. |
| `SUBMITTED` | Submitted and all target resources created. Immutable — cannot be edited or deleted while an associated PIPES resource exists. |

Default status on creation: `DRAFT`.

Transitions:
- `DRAFT → VALIDATED` — triggered by the "Save & Validate" action when the config parses and passes `ConfigValidator`. Reverts to `DRAFT` on subsequent save if validation fails.
- `VALIDATED → DRAFT` — triggered by re-saving a record whose content no longer passes validation.
- `VALIDATED → SUBMITTED` — triggered by the Submit action. Irreversible. A `SUBMITTED` record may become deletable if its target resource is later deleted — see Section 9.

`DiagramRecord` uses the same three-state machine with the same semantics.

### 2. Format Support

`ConfigRecord` supports three formats, selectable in both the UI and API:

| Format | UI CodeMirror mode | API |
|--------|--------------------|-----|
| TOML | TOML syntax highlighting | ✅ |
| JSON | JSON syntax highlighting | ✅ |
| YAML | YAML syntax highlighting | ✅ |

The UI creation/edit page includes a format selector dropdown. Changing the format switches
CodeMirror's syntax highlighting mode accordingly.

### 3. Save vs. Submit

#### Web UI
Two distinct actions on the creation/edit page:

- **Save & Validate**: always persists the record first, then silently attempts full validation
  via `ConfigValidator`. If validation passes, status is set to `VALIDATED`; if it fails, status
  is set (or kept) as `DRAFT`. A success or warning message is shown to the user in either case.
  This is the only way to reach `VALIDATED` status from the UI.
- **Submit**: only enabled when the record is in `VALIDATED` status. Re-runs parse and
  validation, then within a single database transaction transitions the record to `SUBMITTED` and
  creates all target PIPES resource(s). On failure, returns inline errors and the record remains
  `VALIDATED`.

The UI uses a standard Django form POST to the `ConfigRecordCreateView`. No AJAX; the view
handles both actions and redirects on success. The REST API is a separate code path used by
external clients only (see REST API section below).

#### REST API
Save and Submit are a single atomic operation. The caller posts raw config content; the API:

1. Parses the content (TOML/JSON/YAML)
2. Runs `ConfigValidator`
3. On success: within a single database transaction, saves `ConfigRecord` as `SUBMITTED` and
   creates all target resource(s). Returns `201`.
4. On validation failure: rejects entirely — no `ConfigRecord` is saved, returns `400` with
   `{"errors": [...]}`. The caller must fix and repost.
5. On resource creation failure: the transaction rolls back. `ConfigRecord` remains `DRAFT`
   (or is not persisted if not previously saved). Returns `400` with `{"errors": [...]}`.
   No partial resource state is left in the database.

The submit operation is **fully atomic**: `SUBMITTED` status is only reachable if the entire
operation — validation, `ConfigRecord` save, and all target resource creation — succeeds as
one transaction.

There is no API-only save-as-draft endpoint. Draft management is a UI concern.

#### Validate-only endpoint
A dedicated `POST /api/config/validate/` endpoint is retained for client-side pre-validation.
It parses and validates the config content without persisting anything and without creating
resources. Returns `200` on success or `400` with `{"errors": [...]}` on failure. Supports
all three formats (TOML, JSON, YAML).

### 4. Validation

All validation logic lives in `pipes/configloader/validator.py` (`ConfigValidator`). Both the
UI (via AJAX → API) and the REST API call the same validator. Validation errors are:

- **UI**: displayed inline below the CodeMirror editor as a list
- **API**: returned as `{"errors": [...]}` with HTTP `400`

### 5. Config File Structure and Target Resources

#### Top-level discriminator

Every config file must contain a top-level `type` key that determines how the validator
routes the content:

| `type` value | Meaning |
|---|---|
| `"project"` | Creates or appends to a `Project` and its downstream resources |
| `"catalog"` | Creates standalone catalog entries |

#### Project configs

A `type = "project"` config operates in two modes:

| `project_id` present | Result |
|---|---|
| No | Create a new `Project` + downstream resources |
| Yes | Append new child resources to the identified existing `Project` |

**Create-only semantics:** config submission never overwrites or merges into existing records.
Appending adds new child entities (Phase, Model, ModelRun, Dataset, etc.) to an existing
project; it never modifies existing child records. Updating existing records via config
re-submission is out of scope and deferred to a future ADR.

#### Catalog configs

A `type = "catalog"` config creates standalone catalog entries with no `Project` required.
A single config may create multiple catalog types in one submission:

| Target | Notes |
|--------|-------|
| `CatalogProject` | Standalone, no `Project` required |
| `CatalogModel` | Standalone |
| `CatalogDataset` | Standalone |

A single catalog config may create multiple target types (e.g., `CatalogProject` +
`CatalogModel` + `CatalogDataset` in one submission).

### 6. Provenance: `IntakeRecord` in `pipes/intake`

#### Motivation

ADR 0001 defined `SourceBinding` in `pipes/project` to link a source artifact to a `Project`.
That model is renamed `IntakeRecord`, made fully generic on both source and target sides, and
moved to a new dedicated `pipes/intake` app. This generalises provenance to cover:

- `ConfigRecord → Project`
- `ConfigRecord → CatalogProject`
- `ConfigRecord → CatalogModel`
- `ConfigRecord → CatalogDataset`
- `DiagramRecord → Project`
- Any future ingestion source → any future target

#### `IntakeRecord` model

```
IntakeRecord
  # Source — the artifact that was ingested
  source_content_type   FK → ContentType
  source_object_id      PositiveIntegerField
  source                GenericForeignKey('source_content_type', 'source_object_id')

  # Target — the PIPES resource created
  target_content_type   FK → ContentType
  target_object_id      PositiveIntegerField
  target                GenericForeignKey('target_content_type', 'target_object_id')

  # Audit
  created_at   DateTimeField (auto_now_add)
  created_by   FK → User (nullable)

  unique_together: (target_content_type, target_object_id)
  indexes: source_content_type + source_object_id, target_content_type + target_object_id
```

`unique_together` on the target side enforces that each PIPES resource has at most one intake
origin. A `Project` created manually (no config or diagram) has no `IntakeRecord`.

#### Key queries

```python
# "What created this project?"
IntakeRecord.objects.get(target_content_type=ct_project, target_object_id=project.pk)

# "What did this config record create?"
IntakeRecord.objects.filter(source_content_type=ct_config, source_object_id=config_record.pk)

# "What datasets came from config #42?" (one join via project)
Dataset.objects.filter(project__intake_records__source_object_id=42)
```

For non-catalog resources, downstream entities (Phase, Model, ModelRun, Dataset, etc.) inherit
provenance via their parent `Project` — provenance is tracked at the project root only, not
repeated at every downstream entity.

### 7. Access Control

`ConfigRecord` and `DiagramRecord` are full RBAC resources per ADR 0003. On record creation:

- A `UserResourceBinding` is auto-created giving `created_by` the `Admin` role.
- Other users or groups can be granted access via `UserResourceBinding` / `GroupResourceBinding`
  to support collaborative authoring before submission.

Effective role resolution follows ADR 0003 (highest role wins across direct `UserResourceBinding`
and `GroupMembership` roles for groups bound to the record via `GroupResourceBinding`).
`GroupResourceBinding` carries no role — role is determined by each member's `GroupMembership.role`.

#### Two-phase access model

Access to a source record follows two distinct phases:

1. **Draft stage** — access is governed entirely by explicit `UserResourceBinding` /
   `GroupResourceBinding` on the `ConfigRecord` or `DiagramRecord` itself. This allows
   controlled collaboration before any project exists.

2. **Post-submission** — once a source record is linked to a PIPES resource via `IntakeRecord`,
   any user with at least `Viewer` access to that target resource automatically has implied
   `Viewer` access to the originating source record. No additional explicit binding is required.

The workspace listing at `/workspace/config/` surfaces both:
- Records the user has an explicit binding on (draft collaboration)
- Records linked via `IntakeRecord` to resources the user has access to (post-submission discovery)

The minimum role required for each action:

| Action | Minimum role |
|--------|--------------|
| View `ConfigRecord` | Viewer (explicit or implied via `IntakeRecord`) |
| Edit `ConfigRecord` (DRAFT only) | Contributor (explicit binding) |
| Delete `ConfigRecord` (DRAFT only, or SUBMITTED with `note` set) | Admin |
| Submit `ConfigRecord` | Editor |

### 8. Listing Pages

`ConfigRecord`s are surfaced in two places:

1. **Global workspace list** at `/workspace/config/` — shows all `ConfigRecord`s where the
   requesting user has at least `Viewer` access, via either:
   - An explicit `UserResourceBinding` or `GroupResourceBinding` on the `ConfigRecord`
   - An `IntakeRecord` linking the `ConfigRecord` to a resource the user can access

2. **Project detail page** — read-only reference showing the `IntakeRecord` that links a
   `ConfigRecord` (or `DiagramRecord`) to the project, if one exists.

### 9. `note` Field and Deletion Rules

#### `note` field

Both `ConfigRecord` and `DiagramRecord` carry a nullable `note` text field and a `data` field
(storing the raw config content or diagram JSON respectively). The `note` field is available
for general annotations. It is written automatically when a target resource created
by the record is deleted: the application sets `note` to indicate that the ingested resource
has been removed (e.g., `"Ingested project 'P-001' deleted on 2026-05-13"`).

When any target resource (`Project`, `CatalogProject`, `CatalogModel`, `CatalogDataset`) is
deleted, the application checks for an `IntakeRecord` pointing to it, locates the source
record (`ConfigRecord` or `DiagramRecord`), and writes the deletion note. If a source record
has multiple `IntakeRecord` targets and only some are deleted, the note is written only when
the last target is removed.

#### Deletion rules

- A `DRAFT` or `VALIDATED` `ConfigRecord` with no associated `IntakeRecord` target may be
  deleted by a user with `Admin` role on the record.
- A `SUBMITTED` `ConfigRecord` whose `note` field is set (i.e., all its ingested target
  resources have been deleted) may also be deleted by a user with `Admin` role.
- A `SUBMITTED` `ConfigRecord` with no `note` set and an `IntakeRecord` pointing to any
  existing PIPES resource **cannot be deleted** — the application blocks the operation
  regardless of role.
- Deleting a `Project` does **not** cascade to delete its originating `ConfigRecord`. The
  `IntakeRecord` is deleted via cascade from the target side; the `ConfigRecord` itself is
  retained as a historical artifact until explicitly deleted per the rules above.

The same rules apply to `DiagramRecord`.

### 10. Authentication for API

REST API calls require authentication. Users authenticate via:

- **Session cookie** (UI AJAX calls — CSRF token in request header)
- **DRF Token** (external API clients — token obtained from `/account/token/`)

Unauthenticated requests return `401`.

---

## URL Structure

```
# Web UI
GET  /workspace/config/              → ConfigRecord listing
GET  /workspace/config/create/       → Create page (CodeMirror editor)
POST /workspace/config/create/save   → Save as DRAFT (AJAX → API)
POST /workspace/config/create/submit → Submit (AJAX → API)
GET  /workspace/config/<id>/         → Detail / edit page
POST /workspace/config/<id>/save     → Update DRAFT (AJAX → API)
POST /workspace/config/<id>/submit   → Submit existing DRAFT (AJAX → API)

# REST API
POST /api/config/submit/             → Save + validate + create resources (atomic)
POST /api/config/validate/           → Validate only, no persistence
GET  /api/config/                    → List ConfigRecords (authenticated)
GET  /api/config/<id>/               → Retrieve ConfigRecord (authenticated)
```

---

## Consequences

- `SourceBinding` in `pipes/project/models.py` is renamed `IntakeRecord`, made fully generic
  on both sides, and migrated to a new `pipes/intake` app. A Django migration handles the
  rename and data migration.
- `pipes/intake` is a new Django app added to `INSTALLED_APPS`.
- `ConfigRecord` gains a `status` field (`DRAFT` / `SUBMITTED`), a nullable `note` field,
  and a `data` field for storing the raw config content.
  A migration is required.
- `DiagramRecord` gains the same `status` and `note` fields.
- `ConfigRecord` and `DiagramRecord` become full RBAC resources: `UserResourceBinding`
  auto-created on save.
- The workspace config listing query must union explicit bindings with inferred access via
  `IntakeRecord`.
- ADR 0001 entity table entries `Configfile` → `ConfigRecord` and `SourceBinding` →
  `IntakeRecord`. ADR 0001 should be updated to reflect the new names.
