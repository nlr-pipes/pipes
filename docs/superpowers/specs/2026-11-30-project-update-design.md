# Project Update — Design (step 1 of ADR 0030)

ADR 0030 (`docs/ADRs/0030-project-update-all.md`) covers `project`, `project_run`, `model`, `model_run`, `dataset`
and `task`, rolled out one kind at a time in that order. **This document is the design for step 1: `project`, plus the
kind-agnostic infrastructure all later steps reuse.** Each later kind gets its own short design and approval.

## Intent & why

The project overview page (`/project/<pk>/overview/`) has an Actions → "Update Project (coming soon)" item that is a
disabled placeholder. Updating a project's metadata today is possible only in the pipeline viewer: the React
`AttributePanel` edits the root node (`__project__`), runs the impact analysis (ADR 0015), and applies the change
through `ImpactAnalyzeAPI` / `ImpactApplyAPI`.

The user wants **both** surfaces to work: a regular edit form on the overview page, and the existing update on the
pipeline panel. Both must run the **same edit logic** (validate → impact analysis → apply), so a project can never be
changed in a way one surface allows and the other rejects. The overview form is a new, project-specific piece of code.
It must **not** import or reuse any catalog code (catalog helpers, views, templates). Catalog's pattern is the model to
follow: schema-driven fields, re-validation on save, a dedicated edit page, stale-form protection. The code itself is
written fresh for projects.

## Goals

- Actions → "Update <Project label>" on the overview opens a working edit page for the project.
- The edit page is schema-driven: fields, widgets, nesting and repeatable rows derive from the project's Pydantic
  schema, so a schema field added later shows up with no template change (the catalog pattern).
- Review-then-apply: the user edits, clicks **Review changes**, sees the same warning/conflict list the pipeline panel
  shows (ADR 0015), then **Apply**. A plan with a `conflict` cannot be applied.
- One shared server-side module owns schema resolution, validation, impact analysis and the save. Both API endpoints
  and the new view call it. The pipeline panel's behaviour does not change.
- Works for both families: the `project` kind shows as "Use Case" under IFAC. Both families validate it with
  `ProjectValidator`/`ProjectSchema` today (IFAC inherits it), and the form follows that. Labels come from
  `kind_labels_singular`.

## Non-goals

- No change to the React `AttributePanel` or its `RecursiveFieldEditor`. It keeps calling the same two endpoints.
- No update form, route, Actions entry or validator-map entry for `project_run`, `model`, `model_run`, `dataset` or
  `task` in this step; each is its own later step under ADR 0030. The shared module and the form builder are
  kind-agnostic so those steps add only a validator-map entry, a view subclass, a route, an Actions entry and tests.
- No update form for `team` or the catalog kinds (not in ADR 0030).
- No entity versioning. The change still mutates `EntityVersion.metadata` in place, as ADR 0015 decides.
- No change to impact policies (`ProjectUpdatePolicy` etc.) or to the conflict/warning rules.

## Anti-goals

- Importing anything from `pipes/catalog/` or `pipes/family/helpers/metadata_form.py` / `metadata-form-field.html`
  (the catalog form). Success is not "it works", it is "it works and catalog and project stay separable".
- A second copy of the impact/validation/apply rules on the overview side.
- Silent validation skips (see Constraints).

## Constraints & findings from the codebase

- **Impact core is project-domain code, not catalog code:** `pipes/domain/impact.py` (`ImpactAnalyzer`, `ImpactPlan`),
  per-family policies (`pipes/family/contrib/<family>/policies/`), `get_update_policy_class(family)`. These are reused.
- **Existing apply path validates inconsistently.** `ImpactApplyAPI` finds the schema by importing
  `pipes.family.contrib.<family>.schemas.<kind>` and name-matching a class. IFAC has no `schemas/project.py` (its
  schema is `usecase.py`), so for IFAC the import fails and validation is silently skipped. The shared module
  validates the `project` kind with `ProjectValidator`, so IFAC projects are validated too.
- **Validators.** `get_validator_class(family)` returns the orchestrator (`DefaultValidator`/`IfacValidator`), which
  validates a whole config document and has no per-kind lookup. The per-kind `ProjectValidator` (Default; IFAC
  inherits it) has `SCHEMA_CLASS = ProjectSchema` and checks `scheduled_start < scheduled_end`. It is the unit the
  edit path validates a single project's metadata with. IFAC's `UseCaseSchema` is a placeholder that no validator
  uses; wiring it in is out of scope.
- **Intake and edit differ by design.** Intake (`_validate_run_dates_within_project`) rejects runs outside the
  project's dates. The edit path follows ADR 0015: those cases are impact **warnings**, not rejections, and
  `ProjectUpdatePolicy` never emits `conflict` for a project today.
- `ProjectSchema` fields: `name`, `title`, `description`, `owner` (`Person`: email, first_name, last_name),
  `assumptions`, `requirements` (`name` + `value: Any`), `scenarios`, `sensitivities`, `milestones` (name,
  description, `date`; the schema text says "within the project range" but no validator enforces it),
  `scheduled_start`, `scheduled_end` (datetime,
  `YYYY-MM-DD`). Lists of nested models need repeatable rows. `Requirement.value` is `Any` and needs a defined widget
  rule (see Left to the builder).
- Permissions: API requires Editor (level 3) or superuser. The Actions menu is currently `{% if is_admin %}` (level 4).
  Delete stays Admin-only.
- `EntityVersion.metadata` is stored as JSON. Dates are strings in storage; the form must round-trip them unchanged
  when untouched.
- CLAUDE.md: helper modules live in `pipes/<app>/helpers/`; ADR first, then update the ADR table and CLAUDE.md
  project tree/module notes; confirmations are centered modals; square corners; tests run via
  `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`.
- Deployed data: no schema or data migration is needed (metadata stays JSON in place).

## Approaches considered

- **A. Shared project-update module + server-rendered form on the overview (chosen).** A new
  `pipes/project/helpers/` module holds schema resolution, validation, planning and applying. The two APIs become thin
  wrappers; the new `ProjectUpdateView` with its own schema-driven field builder and template calls the same module.
  Trade-off: two field editors (React and Django) that share rules but not rendering code.
- **B. Embed the React `AttributePanel` on the overview.** Shares the most UI code, but adds a React island to a
  server-rendered page and gets no schema-driven form, so it learns nothing from catalog's pattern. Rejected.
- **C. Overview form calling the existing JSON APIs from Alpine.** Least backend work, but the schema lookup and
  validation stay duplicated inside the API views, and server-side form errors are awkward. Rejected.

The user picked A.

## Design

### 1. Shared module — `pipes/domain/helpers/entity_update.py`

Single entry points, both taking an `Entity` and a full proposed `metadata` dict:

- `resolve_validator(entity)` → for kind `project`, `ProjectValidator` (a small `{kind: validator}` map in this
  module, so a kind is added by adding one entry). For every other kind, the existing behaviour is moved here
  unchanged (import `pipes.family.contrib.<family>.schemas.<kind>`, name-match the class, raw Pydantic check,
  skipped when absent), so the panel's behaviour for `project_run`/`model`/etc. does not change.
- `validate_metadata(entity, proposed)` → list of error strings (empty when valid), using the validator above.
- `plan_update(entity, proposed)` → computes `proposed_changes` (keys whose value differs from the current version),
  runs `ImpactAnalyzer`, returns the `ImpactPlan`.
- `apply_update(entity, proposed)` → re-runs `plan_update` (server-side guard), refuses on `can_apply == False`,
  validates, then saves `EntityVersion.metadata` and syncs `Entity.name` when `metadata['name']` changed, inside a
  transaction. Returns a result object (`ok`, `plan`, `errors`). It stores the **raw proposed dict** (as the panel
  does today), not the validator's normalised `model_dump`, so both surfaces write identical bytes and untouched
  fields are never rewritten.

`ImpactAnalyzeAPI` and `ImpactApplyAPI` keep their URLs, auth, request/response JSON and status codes (`400`, `403`,
`404`, `409`, `422`), and delegate to this module. The one intended behaviour change: `project` entities in every
family, IFAC included, are validated with `ProjectValidator` instead of being silently skipped.

### 2. Overview form — new view, own field builder, own template

- URL: `project/<int:pk>/update/`, name `project_update`, view `pipes/project/views/ProjectUpdateView.py`, a thin subclass of a new `EntityUpdateBaseView` (`pipes/domain/views/EntityUpdateBaseView.py`; the form flow, written once, reused by later kinds)
  (one-class-per-file, like the other `Project*` views).
- Permission: login required; Editor (level 3) or superuser, same gate as the APIs. Viewers/Contributors get
  `PermissionDenied`. The overview's Actions item links here for anyone with `is_editor`; the Actions dropdown is
  shown to editors as well as admins, with the Danger Zone (Delete) section still Admin-only.
- Field building lives in `pipes/domain/helpers/entity_form.py`, written for the project hierarchy (kind-agnostic, no catalog import): `build_entity_form_fields(meta,
  schema_class)` returns descriptors (name, label from the schema `title`/field name, widget, value, dotted
  `post_name`, nested group, repeatable rows), and `read_entity_form_submission(meta, schema_class, post)` rebuilds
  the metadata dict from POST using the same `post_name`s so render and read-back cannot drift. The schema class comes
  from `resolve_validator(entity).SCHEMA_CLASS`. Unchanged fields round-trip exactly (an untouched submit produces
  metadata equal to the stored one, so the change list is empty).
- Template: `pipes/project/templates/entity-update.html` (extends `base.html`, project left sidebar like the other
  project pages) plus a project-owned recursive field partial `partials/entity-form-field.html` (name chosen so it
  cannot be confused with the catalog partial of a similar name).
- Flow (stateless between requests, no server-side draft):
  1. `GET` renders the form from the current metadata.
  2. `POST action=review` rebuilds metadata from the form, runs `validate_metadata` and `plan_update`. Validation
     errors re-render the form with the user's attempted values. Otherwise render the same page in review mode: change
     summary (from → to), affected-entities list (warnings and conflicts, as in ADR 0015), **Back to edit** and
     **Apply** (disabled when `can_apply` is false).
  3. `POST action=apply` calls `apply_update`. Success redirects to the overview with a success message. A refusal
     (new conflict, validation error) re-renders review/edit with the message.
- Stale-form protection (catalog's pattern, own implementation): the form carries a hidden fingerprint of the current
  `EntityVersion.metadata`; a review or apply whose fingerprint no longer matches is refused with "This project
  changed since you opened it. Reload and try again."
- Apply is a centered Bootstrap modal confirm, never `confirm()`; square corners; template classes match the other
  project pages.

### 3. Overview page

`project-overview.html`: replace the disabled placeholder with a link to `project_update`, labelled
`Update {{ kind_labels_singular.project|default:"Project" }}`; gate the Actions dropdown on `is_editor` and keep the
Danger Zone block inside `{% if is_admin %}`.
### 4. Docs

- New ADR `docs/ADRs/0030-project-update.md` (written before implementation, per CLAUDE.md) describing the shared
  module, the two surfaces, permissions and family-awareness. Add it to `docs/claude/04-adrs-table.md`.
- Update ADR 0015's Updated line and its API section to say the endpoints delegate to the shared module (state facts,
  no change-history language).
- Update CLAUDE.md project tree (`project/helpers/`, `ProjectUpdateView`, new templates) and
  `docs/claude/02-project-modules.md` `project` entry.

### 5. Tests (Django `TestCase`/`APITestCase`, per-view modules under `pipes/project/tests/`)

- Shared module: validate/plan/apply for Default and IFAC projects; IFAC is validated (regression for the silent
  skip); conflict refuses apply; name sync; no-op change produces an empty change list.
- API wrappers: existing `test_impact_apis.py` keeps passing unchanged.
- `ProjectUpdateView`: permission matrix (viewer/contributor denied, editor/admin/superuser allowed), GET renders
  every schema field incl. nested rows, review with a date shrink shows the downstream warnings, validation error
  re-renders with attempted values, apply persists + redirects, stale fingerprint refused, untouched submit yields no
  changes.
- Field builder/reader: round-trip identity on a sample project metadata for Default and IFAC schemas.
- Overview: Update link present and enabled for editors; absent for viewers/contributors.

## Decisions by the user

- Both surfaces must exist, sharing the same edit logic.
- Do not reuse catalog code for project; write project-specific code, following catalog's pattern.
- Approach A.

## My calls (marked so they can be corrected)

- Overview form uses the same review-then-apply impact step as the panel (the user asked for the same edit logic).
- Update visible to Editors (level 3), matching the API, rather than Admin only.
- Project name editable, synced to `Entity.name`, as `ImpactApplyAPI` does today.
- Only the `project` kind gets a form now; the shared module is kind-generic.
- Dedicated URL `project/<pk>/update/` (not an in-place edit on the overview).
- Stale-form fingerprint included; new ADR number 0030.
- Validation for `project` uses `ProjectValidator`, which makes IFAC validated on apply. Other kinds keep today's
  schema-only check, moved into the shared module unchanged.
- The edit path keeps ADR 0015's warnings-only impact rule, so unlike intake it does not reject a project whose new
  dates leave existing runs outside the range; it warns. The conflict-blocks-Apply path is tested with a stubbed plan
  because no real project change produces a `conflict` today.
- Apply stores the raw proposed dict (same as the panel). Date inputs show the first 10 characters and write back the
  original stored string when the date is unchanged, so an untouched submit changes nothing.
- IFAC's `UseCaseSchema` stays unwired (out of scope); the IFAC form uses `ProjectSchema`, same as intake.

## Left to the builder

- Exact widget for `Requirement.value` (`Any`): a text input stored as a string when the existing value is missing,
  null or a string; a `json` text input (list, dict, number, bool shown as JSON, parsed back on edit, raw text kept
  when it does not parse) when the existing value is any other type. Typed `[...]`/`{...}` text in the text input
  stores the parsed list or dict. See ADR 0030.
- Exact module/function names beyond those listed, and template/CSS details, following the existing project pages.
- How the date fields post (`<input type="date">` vs text) so untouched values round-trip exactly.
- Whether `plan_update` returns the dataclass directly or a thin wrapper, as long as the API JSON is unchanged.
