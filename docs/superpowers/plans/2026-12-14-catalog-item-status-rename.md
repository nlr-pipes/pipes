# Catalog Item Status Rename Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rename catalog item statuses `curation_required`/`version_curated` to `uncurated`/`published` everywhere, and ship a SQL script for existing rows.

**Architecture:** Mechanical rename of enum members, stored strings, labels, step keys and CSS classes; tests renamed first so they fail, then code. Data conversion is a standalone SQL script, never executed by the agent.

**Tech Stack:** Django, Django templates, pytest-style Django tests via docker compose, Markdown docs.

**Spec:** `docs/superpowers/specs/2026-12-14-catalog-item-status-rename-design.md`

## Global Constraints

- New enum: `UNCURATED = 'uncurated', 'Uncurated'`; `IN_CURATION = 'in_curation', 'In Curation'`; `PUBLISHED = 'published', 'Published'`.
- Old -> new strings: `curation_required`->`uncurated`, `version_curated`->`published`, `CURATION_REQUIRED`->`UNCURATED`, `VERSION_CURATED`->`PUBLISHED`, "Curation Required"->"Uncurated", "Version Curated"->"Published" (prose "curation required"/"version curated" likewise, adjust a/an).
- Do NOT touch: `pipes/catalog/migrations/0002_*`, `0003_*`, `pipes/catalog/migrations/helpers/per_catalog_items.py`, and the expected old values in `pipes/catalog/tests/test_legacy_migration.py` (they describe migration 0003's behaviour).
- Keep `published_by`, `published_at`, "Publish to Catalog", "Approved Public", "Version Initialized" names.
- No new migration file. Never run SQL against any database. Tests: `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`.
- ADRs state current behaviour; update each touched ADR's `**Updated:**` date to 2026-12-14.

## Review Focus

- Row left on an old value after deploy matches no status (covered by the SQL script's verification query, Task 2).
- API `?status=curation_required` must now return 400 listing the new values (Task 1 test).
- Browse `?status=` facet and its chips/labels show Uncurated/Published without the old HTML mapping (Task 1 test).
- Stepper still renders each step (keys renamed in `lifecycle.py` and `curation-stepper.html` together) (Task 1 test).
- Leftover old strings in docs/tests (Task 4 grep).

---

### Task 1: Rename in code and tests

**Files:**
- Modify: `pipes/catalog/models.py`, `pipes/catalog/helpers/lifecycle.py`, `pipes/catalog/apis/CatalogItemListAPI.py`, `pipes/catalog/apis/CatalogItemsAPI.py`, `pipes/catalog/views/CatalogDetailView.py`, `pipes/catalog/views/CatalogItemActionView.py`, `pipes/catalog/templatetags/catalog_tags.py`, `pipes/catalog/static/css/catalog.css`, templates under `pipes/catalog/templates/` (`catalog-browse.html`, `catalog-detail.html`, `catalog-item-detail.html`, `partials/curation-stepper.html`, `partials/curation-public-approval.html`, `partials/catalog-item-pending-block.html`, `partials/catalog-item-live-actions.html`, `partials/browse-status-badges.html`, `partials/browse-list-table.html`)
- Modify tests: every file under `pipes/catalog/tests/` and `pipes/assistant/tests/test_tools.py` that uses the old values (except the do-not-touch parts above)

**Interfaces:**
- Produces: `CatalogItemStatus.UNCURATED/IN_CURATION/PUBLISHED`; stepper step keys `'uncurated'`, `'in_curation'`, `'published'` (was `curation_required`/`version_curated`); CSS classes `k-status-uncurated`, `k-status-published` (was `k-status-required`/`k-status-curated`); `catalog_tags` badge default `'k-status-uncurated'`.

- [ ] **Step 1: Rename in tests** — apply the Global Constraints mapping to the tests listed, including `factories.py` default `status='uncurated'` and `CatalogItemStatus.PUBLISHED`. Add to `test_catalog_api.py` a test `test_old_status_value_rejected` asserting `ITEMS + '?status=curation_required'` returns 400 and the message contains `uncurated, in_curation, published`. In `test_catalog_browse_view.py` the status-facet test (around line 196) must expect `['uncurated', 'in_curation', 'published']` and labels `Uncurated`/`Published`.
- [ ] **Step 2: Run catalog + assistant tests, confirm failures**

Run: `docker compose exec app python manage.py test pipes.catalog pipes.assistant --settings pipes.settings.local`
Expected: FAIL (AttributeError `UNCURATED` and similar).

- [ ] **Step 3: Rename in code** — models, lifecycle (including the stepper tuple keys/labels at ~lines 467-469), API descriptions and 400 message source, templates, `catalog_tags.py`, `catalog.css`. In `catalog-browse.html` delete the label-mapping workarounds (lines ~112 and ~191) so labels come from the enum (`st.label`, `af.label`), keeping the `Approved Public`->`Public` and `Not Public`->`Private` mappings. Change the comment/docstrings in `models.py` and `lifecycle.py` that mention old names.
- [ ] **Step 4: Check the model default** — Run `docker compose exec app python manage.py makemigrations --check --dry-run --settings pipes.settings.local`. Expected: "No changes detected". If it reports an `AlterField` for `CatalogItem.status` (default only), do not generate it; report it to the owner and wait.
- [ ] **Step 5: Run tests, confirm pass**

Run: `docker compose exec app python manage.py test pipes.catalog pipes.assistant --settings pipes.settings.local`
Expected: all PASS.
- [ ] **Step 6: Commit** `refactor(catalog): rename item statuses to uncurated/published` (code + tests only).

### Task 2: SQL script for existing rows

**Files:**
- Create: `scripts/sql/catalog_item_status_rename.sql`

- [ ] **Step 1: Write the script** for table `pipes_catalog_items`, column `status`, in one `BEGIN; ... COMMIT;`: a "before" query (`SELECT status, count(*) ... GROUP BY status`), `UPDATE ... SET status='uncurated' WHERE status='curation_required'`, `UPDATE ... SET status='published' WHERE status='version_curated'`, an "after" query, and a final query that returns rows whose status is not in (`uncurated`,`in_curation`,`published`) (must be empty). Header comment: run once per database after deploying the new code; idempotent; includes a commented rollback block with the reverse updates.
- [ ] **Step 2: Do not execute it.** Re-read it once for the table/column names against `models.py` (`db_table`, `status`).
- [ ] **Step 3: Commit** `chore(catalog): add SQL script for the status rename`.

### Task 3: Docs, ADRs, history

**Files:**
- Modify: ADRs `0012, 0016, 0019, 0020, 0023, 0024, 0029, 0039`; `docs/claude/02-project-structures.md`, `docs/claude/04-adrs-table.md`; `CLAUDE.md` if it mentions the values; `docs/wagtail/**` (full-docs 05, 06, 07, 08, 10, 11; side-docs catalog-space files); `docs/superpowers/specs/2026-12-01-catalog-master-self-submission-design.md`; `docs/superpowers/plans/2026-11-22-catalog-item-versioning.md`, `2026-12-01-catalog-master-self-submission.md`; `README.md` / `cli/README.md` if affected.

- [ ] **Step 1: List occurrences** — `git grep -n -i -E "curation_required|version_curated|curation required|version curated" -- docs README.md cli CLAUDE.md`.
- [ ] **Step 2: Apply the mapping** file by file, reading each hit in context (e.g. "Version Curated" as a stage name becomes "Published", `k-status-*` class names in the 2026-11-22 plan, ADR 0019's status enum/example JSON). Do not rewrite the new `2026-12-14` spec/plan. Where docs now say "Published" status next to "Approved Public", keep the two clearly distinct.
- [ ] **Step 3: Update ADR `**Updated:**` dates**; ADR 0029 gets a short note that the status is stored as `uncurated`/`in_curation`/`published`, stated as current fact, and that `scripts/sql/catalog_item_status_rename.sql` converts databases that held the old strings.
- [ ] **Step 4: Commit** `docs(catalog): use uncurated/published statuses`.

### Task 4: Final verification

- [ ] **Step 1:** `git grep -n -i -E "curation_required|version_curated|curation required|version curated"` — Expected: hits only in `0002`/`0003` migrations, `per_catalog_items.py`, `test_legacy_migration.py`, the SQL script, and the 2026-12-14 spec/plan.
- [ ] **Step 2:** Full run: `docker compose exec app python manage.py test --settings pipes.settings.local` — Expected: PASS.
- [ ] **Step 3:** Report to the owner: the two commands to run the SQL on local and AWS, and the Step 4 `makemigrations` result.
