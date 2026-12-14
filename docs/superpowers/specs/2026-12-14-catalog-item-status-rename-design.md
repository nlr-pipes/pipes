# Catalog item status rename — design

**Date:** 2026-12-14

## Intent
The catalog item statuses are shown to users as Uncurated / In Curation / Published (Browse filter already maps the
old labels in HTML). Make the stored values, enum, labels, API, docs and tests use the same names.

## Goals
- `CatalogItemStatus` becomes `UNCURATED='uncurated'`, `IN_CURATION='in_curation'`, `PUBLISHED='published'`.
- Every code path, template, test, doc, ADR, plan and spec uses the new values and labels.
- A reviewable SQL script converts existing rows (local and AWS); the owner runs it.

## Non-goals / anti-goals
- No Django migration file and no `manage.py migrate` for this change. The script is the only database step.
- No API aliases for the old values (no external clients).
- `published_by` / `published_at` (Approved Public step) and "Publish to Catalog" keep their names.
- Migrations `0002`, `0003` and `migrations/helpers/per_catalog_items.py` are history and stay unchanged.
- The assistant never runs the SQL against any database.

## Constraints
- `choices` is a callable, so the enum change itself needs no schema migration. The model default changes to
  `UNCURATED`; `makemigrations --check` may report a default-only `AlterField` (no SQL, no data effect). If it does,
  stop and ask the owner before generating anything.
- Docs describe the current system: no change-history wording outside historical specs/plans, which are rewritten
  in place at the owner's request.

## Approaches
1. Data migration only — automatic wherever `migrate` runs; owner wants control on AWS.
2. SQL script only (**chosen**) — no migration file; owner runs it per database.
3. Both — rejected, owner wants to avoid a migration.

## Rows affected
`pipes_catalog_items.status`: `curation_required` -> `uncurated`, `version_curated` -> `published`.
Between deploying the code and running the script, existing items match no status.
