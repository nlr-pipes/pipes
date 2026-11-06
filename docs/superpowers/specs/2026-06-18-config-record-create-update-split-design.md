# Spec: Split ConfigRecordCreateView into Create + Update Views

**Date:** 2026-06-18
**ADR:** 0005 — `docs/ADRs/0005-config-intake.md`

---

## Goal

Split the single monolithic `ConfigRecordCreateView` (which handles creation, editing, validation, and submission via a `?id=` query param) into two focused views:

- `ConfigRecordCreateView` — creates a new `ConfigRecord` and redirects to the update view
- `ConfigRecordUpdateView` — handles all editing, validation, and submission for an existing record

---

## Problem with the Current Design

`ConfigRecordCreateView` is ~250 lines handling four distinct concerns:
- New record creation
- Editing an existing record (loaded via `?id=`)
- Validation
- Full entity submission (project, runs, models, teams, handoffs)

All driven by `?id=` query param instead of a proper resource URL. The single template (`config-record-create.html`, 423 lines) branches on `{% if record %}` throughout.

---

## URL Structure

Replace the single `?id=` pattern with two clean resource URLs:

| Method | URL | View | URL name |
|---|---|---|---|
| GET/POST | `/myproject/configs/create/` | `ConfigRecordCreateView` | `myproject_config_record_create` |
| GET/POST | `/myproject/configs/<id>/` | `ConfigRecordUpdateView` | `myproject_config_record_update` |
| GET/POST | `/catalog/configs/create/` | `ConfigRecordCreateView` | `catalog_config_record_create` |
| GET/POST | `/catalog/configs/<id>/` | `ConfigRecordUpdateView` | `catalog_config_record_update` |

Existing URLs unchanged:
- `/myproject/configs/` — `ConfigRecordListView`
- `/myproject/configs/<id>/delete/` — `ConfigRecordDeleteView`
- `/configs/<id>/access/group/add/` — `ConfigRecordAccessGroupAddView`
- `/configs/<id>/access/group/<gid>/revoke/` — `ConfigRecordAccessGroupRevokeView`

All places that currently link to `?id=<pk>` are updated to use the new `myproject_config_record_update` / `catalog_config_record_update` URL names.

---

## ConfigRecordCreateView

**File:** `pipes/config/views/ConfigRecordCreateView.py` (rewritten)

**Template:** `config-record-create.html` (simplified)

### GET
Renders a minimal creation form:
- Name (text input, required)
- Format selector (TOML / JSON / YAML)
- Content (file upload or paste area — CodeMirror optional, no validate/submit buttons)
- Save button

### POST
1. Validate: name present, format valid
2. Create `ConfigRecord(name, format, content, family, status=DRAFT, is_catalog, created_by)`
3. Redirect to `ConfigRecordUpdateView` for the new record's PK (`myproject_config_record_update` or `catalog_config_record_update`)
4. On error: re-render the create form with error messages

No validation, no submission, no entity creation happens here.

---

## ConfigRecordUpdateView

**File:** `pipes/config/views/ConfigRecordUpdateView.py` (new file)

**Template:** `config-record-update.html` (new file, extracted from current `config-record-create.html`)

### GET
- Load `ConfigRecord` by `<id>` from URL kwargs — return 404 if not found
- Render the full editor: name, format, content in CodeMirror, status badge, actions dropdown

### POST — action=`save`
1. Update name, format, content on the existing record
2. Parse content; if parse fails, re-render with errors (no save)
3. Attempt validation; set status to `VALIDATED` or `DRAFT` accordingly
4. Save record
5. On success: redirect back to the update view with a success message
6. On validation errors: re-render with errors (record is still saved as DRAFT)

### POST — action=`submit`
1. Verify record status is `VALIDATED` or `SUBMITTED`
2. Run full validation
3. Create all entity objects: project → project_runs → models → teams → handoffs (logic moved wholesale from current view, no changes)
4. Mark `ConfigRecord.status = SUBMITTED`
5. Create `CatalogEntry` if `is_catalog`
6. Redirect to `project_overview`

### Template features
- CodeMirror editor
- Status badge (Draft / Validated / Submitted)
- Save and Submit buttons
- Actions dropdown: Go to Project, Manage Access, Delete
- Collaborators modal
- Deletion note banner (when linked project deleted)
- No "New Config" vs "Edit Config" branching — always an existing record

---

## Files Changed

| File | Action |
|---|---|
| `pipes/config/views/ConfigRecordCreateView.py` | Rewrite — simplified create-only logic |
| `pipes/config/views/ConfigRecordUpdateView.py` | Create — all edit/validate/submit logic |
| `pipes/config/views/__init__.py` | Export `ConfigRecordUpdateView` |
| `pipes/config/urls.py` | Add `<id>/` URL patterns for both sections |
| `pipes/config/templates/config-record-create.html` | Simplify — minimal creation form only |
| `pipes/config/templates/config-record-update.html` | Create — full editor, extracted from current create template |
| `pipes/config/templates/config-record-list.html` | Update Name link to use `config_record_update` URL |
| Any other templates linking to `?id=` | Update to use new URL names |

---

## Link Updates

All `?id=<pk>` links are replaced:

| Location | Old | New |
|---|---|---|
| `config-record-list.html` Name column | `?id={{ record.pk }}` | `{% url 'myproject_config_record_update' record.pk %}` |
| `config-record-list.html` (catalog) | `?id={{ record.pk }}` | `{% url 'catalog_config_record_update' record.pk %}` |
| `myproject.html` "Create from Config" | `myproject_config_record_create` | unchanged (goes to create view) |
| Any other `?id=` references | search and update | use section-appropriate update URL |

---

## Out of Scope

- Changes to the submit entity-creation logic (moved as-is)
- Changes to the validation logic (moved as-is)
- API views (`ConfigSubmitAPI`, `ConfigValidateAPI`) — unchanged
- Access group views — unchanged
