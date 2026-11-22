# Catalog Item Versioning & Visible Curation Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the shared-`CatalogItem` + `CatalogCurationItem` design with one `CatalogItem` per (catalog, entity). Each row holds its own live and pending metadata copies of an in-place-edited master. Add a visible curation workflow (stepper, What's next, overview, history), and migrate the deployed data without loss.

**Architecture:** The work happens in three phases so the suite stays green after every task.
- **Phase A** (Tasks 1–4) is additive: new nullable fields, pure helpers, a lifecycle service, the data migration and its dry-run command. Old code keeps working on the old structures.
- **Phase B** (Tasks 5–14) switches one surface at a time to the new fields and the new visibility module. Each task rewrites that surface's tests on shared factories.
- **Phase C** (Tasks 15–16) removes the old structures in a final migration, deletes dead code, and updates the docs.

**Tech Stack:** Django 5 + PostgreSQL, DRF + drf-spectacular, Django templates + Alpine.js/HTMX, Pydantic schemas (via `get_catalog_schema_class`).

**Spec:** `docs/ADRs/0029-catalog-item-versioning-and-curation-workflow.md`. Read it before any task. Section numbers below (§N) refer to it.

## Global Constraints

- Run tests only with `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`. Never use `.venv` or pyenv (CLAUDE.md §7).
- Data must be preserved. `python manage.py migrate` must run with no errors on a fresh DB and on a copy of the deployed DB (§13).
- New non-model, non-view modules go in `pipes/catalog/helpers/` (CLAUDE.md §8).
- Status values, verbatim: `curation_required` / "Curation Required", `in_curation` / "In Curation", `version_curated` / "Version Curated". The master label is "Version Initialized". The public flag label is "Approved Public".
- Fingerprint: `hashlib.sha256(json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode()).hexdigest()`.
- History line format: `f"{timezone.localtime(now):%Y-%m-%d %H:%M} · {actor} · {action}"`, plus `f' · "{comment}"'` when a comment is given. `actor` = `user.get_full_name() or user.email`, or `system` in migrations.
- Role levels: Viewer 1, Contributor 2, Editor 3, Curator 4, Admin 5. Curator checks are exact role+binding (`role__name='Curator'`), never `level >=`, and Admin never implies Curator (ADR 0021). Superuser bypasses every check.
- Final reverse accessors: `Catalog.catalog_items`, `CatalogGroup.catalog_items`, `Entity.catalog_items`. This deliberately deviates from §1's `related_name='items'`, which would clash with the M2M `items` fields during Phase B. Task 16 records the deviation in the ADR.
- Code never reads pending metadata for a viewer who fails `can_see_pending` (Task 3). Search, Examples, the API and the assistant read `live_metadata` only (§10, §11).
- Copy rules: user-facing text in plain active voice. Errors say what went wrong and how to fix it.

## Review Focus

1. **Stale or double-submitted curation forms.** Two curators act at once, or the browser replays a POST. Expected: the second request is refused with "This item changed since you opened it. Reload and try again." State is never corrupted (the §2 invariant always holds). Pinned in Task 2 (`test_transition_rejects_stale_expected_status`) and Task 7 (`test_post_with_stale_pending_fingerprint_is_rejected`).
2. **Dirty legacy data in the migration.** This covers: `approved_public=True` with no curated catalog; no `CatalogCurationItem` row; `curated_by` null; empty `{}` metadata; an item in a `CatalogGroup` of a different catalog than the one it's linked through; duplicate (catalog, entity) pairs. Expected: the migration completes and the report lists each case. Pinned in Task 4.
3. **Cross-catalog or foreign IDs in POSTs.** This covers group assignment to another catalog's group, an add-item `entity_id` the Admin can't see, and a remove/restore of an item pk from another catalog. Expected: 404/403, never a write. Pinned in Tasks 9 and 10.
4. **Unsynced family schema** (`get_catalog_schema_class` returns `None`). Expected: the item and master pages still render via the fallback display. Edit and curate POSTs refuse with the existing "No schema is registered for family …" message instead of crashing. Pinned in Tasks 6, 7 and 8.
5. **Retired master.** Expected: catalog copies stay fully usable. Pull-in and the "master changed" notice are hidden, the "Master retired" badge shows, and the master edit page returns 404. Pinned in Tasks 2, 6 and 8.

---

## File Structure

**Create**
- `pipes/catalog/helpers/fingerprint.py`: `metadata_fingerprint()`. Pure, no model imports, so migrations can use it.
- `pipes/catalog/helpers/lifecycle.py`: every state transition on a `CatalogItem` (§2, §3, §5, §6). It's the only code that writes `status`, `live_*`, `pending_*`, `dismissed_fingerprint`, `approved_public`, `archived` or `note`.
- `pipes/catalog/helpers/visibility.py`: the new visibility and permission rules (§7, §8), for catalog items and masters.
- `pipes/catalog/helpers/legacy_migration.py`: `migrate_shared_items(apps, report)`, shared by migration 0012 and the dry-run command.
- `pipes/catalog/management/commands/catalog_migration_report.py`: the dry run (§13).
- `pipes/catalog/migrations/0011_catalogitem_per_catalog_fields.py`, `0012_split_shared_catalog_items.py`, `0013_remove_shared_catalog_structures.py`.
- `pipes/catalog/views/CatalogItemDetailView.py` (replaces the Model/Dataset detail views), `CatalogItemActionView.py`, `CatalogItemAddView.py`, `CatalogItemRemoveView.py`, `CatalogItemRestoreView.py`, `CatalogMasterDetailView.py`, `CatalogMasterEditView.py`, `CatalogMasterDeleteView.py`, `CatalogLegacyRedirectView.py`.
- `pipes/catalog/templates/catalog-item-detail.html`, `catalog-master-detail.html`, `catalog-master-edit.html`, `partials/curation-stepper.html`, `partials/curation-whats-next.html`, `partials/curation-history.html`, `partials/curation-overview.html`, `partials/catalog-item-remove-modal.html`.
- `pipes/catalog/tests/factories.py`: shared fixtures, used by every rewritten test.
- `pipes/catalog/tests/test_fingerprint.py`, `test_lifecycle.py`, `test_visibility.py`, `test_legacy_migration.py`, `test_catalog_item_detail_view.py`, `test_catalog_item_action_view.py`, `test_catalog_master_views.py`, `test_catalog_item_add_remove_views.py`.

**Delete** (in the task named)
- `CatalogItemEditView.py`, `CatalogItemCurateView.py`, `catalog-item-edit.html`, `catalog-item-curate.html` (Task 7).
- `CatalogModelDetailView.py`, `CatalogDatasetDetailView.py`, `catalog-model-detail.html`, `catalog-dataset-detail.html`, `CatalogModelDeleteView.py`, `CatalogDatasetDeleteView.py` (Task 6 / Task 8).
- `test_catalog_curation.py`, `test_catalog_curator_role.py` (`CatalogItemCurateView*` classes), `test_catalog_curation_chips.py`, `test_catalog_model_detail_view.py`, `test_catalog_dataset_detail_view.py`. Each one's still-relevant cases are re-expressed in the new test modules of the owning task.

---

## Phase A: Additive

### Task 1: Per-catalog fields, fingerprint helper, test factories

**Files:**
- Create: `pipes/catalog/helpers/fingerprint.py`, `pipes/catalog/migrations/0011_catalogitem_per_catalog_fields.py`, `pipes/catalog/tests/factories.py`, `pipes/catalog/tests/test_fingerprint.py`
- Modify: `pipes/catalog/models.py` (`CatalogItem`)

**Interfaces:**
- Produces:
  - `metadata_fingerprint(metadata: dict | None) -> str`. Returns `''` for `None`.
  - `CatalogItem.Status` (TextChoices: `CURATION_REQUIRED`, `IN_CURATION`, `VERSION_CURATED`).
  - New `CatalogItem` fields, exactly as §1, all nullable/blank in this task:
    - `catalog` FK `Catalog` CASCADE `related_name='catalog_items'` null
    - `group` FK `CatalogGroup` SET_NULL `related_name='catalog_items'` null
    - `live_metadata` / `pending_metadata` JSON null
    - `live_fingerprint` / `pending_fingerprint` / `dismissed_fingerprint` Char(64) blank default `''`
    - `status` Char(20) choices, default `curation_required`
    - `archived` Bool default False
    - `archived_by` / `curation_started_by` / `curated_by` FK User SET_NULL null `related_name='+'`, with matching `*_at` DateTime null
  - `entity_version` becomes `null=True` (still PROTECT).
  - `CatalogItem.has_live` and `has_pending` properties, plus a `CatalogItem.clean()` that raises `ValidationError` when `group.catalog_id != catalog_id`.
  - `factories.py`:
    - `make_roles() -> dict[str, AccessRole]` (idempotent, keyed by name)
    - `make_user(username, superuser=False) -> User`
    - `make_master(name, kind='catalog_model', family='default', owner=None, metadata=None) -> Entity`. Creates `Entity` plus one current `EntityVersion`, plus an Admin `UserResourceBinding` for `owner`. Default metadata is valid `CatalogModelSchema`/`CatalogDatasetSchema` content.
    - `make_catalog(name, is_public=False, admin=None) -> Catalog`
    - `make_group(catalog, name, order=0) -> CatalogGroup`
    - `bind(user, resource, role_name) -> GroupMembership`. Creates an `AccessGroup`, a `GroupMembership` and a `GroupResourceBinding`.
    - `make_catalog_item(catalog, entity, status='curation_required', live=None, pending=None, group=None, approved_public=False, archived=False) -> CatalogItem`. Fills the fingerprints from `live`/`pending`, and when both are `None`, sets pending from the master per status.

- [ ] **Step 1: Write the failing tests** in `test_fingerprint.py`:
  - `test_fingerprint_is_key_order_independent`: `metadata_fingerprint({'a': 1, 'b': 2}) == metadata_fingerprint({'b': 2, 'a': 1})`
  - `test_fingerprint_differs_on_value_change`
  - `test_fingerprint_of_none_is_empty_string`
  - `test_fingerprint_is_64_hex_chars`: `re.fullmatch(r'[0-9a-f]{64}', fp)`
  - `test_catalog_item_clean_rejects_group_from_other_catalog`: `ValidationError` raised.
  - `test_factory_make_catalog_item_defaults_pending_from_master`: `item.pending_metadata == entity.current_version.metadata` and `item.pending_fingerprint == metadata_fingerprint(...)`.
- [ ] **Step 2: Run them and confirm they fail.** Run `docker compose exec app python manage.py test pipes.catalog.tests.test_fingerprint --settings pipes.settings.local`. Expected: ImportError / FAIL.
- [ ] **Step 3: Implement** the fields, `Status`, properties, `clean()`, `fingerprint.py` and `factories.py`. Generate `0011` with `docker compose exec app python manage.py makemigrations catalog --name catalogitem_per_catalog_fields --settings pipes.settings.local`. Then review the file: it must contain only `AddField`s plus the `AlterField` of `entity_version` to `null=True`.
- [ ] **Step 4: Run the new tests plus the full catalog suite and confirm nothing broke.** Run `docker compose exec app python manage.py test pipes.catalog pipes.config pipes.assistant --settings pipes.settings.local`. Expected: all PASS.
- [ ] **Step 5: Commit.** `feat(catalog): add per-catalog CatalogItem fields and fingerprint helper (ADR 0029)`

### Task 2: Lifecycle service

**Files:**
- Create: `pipes/catalog/helpers/lifecycle.py`, `pipes/catalog/tests/test_lifecycle.py`

**Interfaces:**
- Consumes: Task 1 fields, `metadata_fingerprint`.
- Produces (every function runs in `transaction.atomic()`, re-reads the row with `select_for_update()`, appends one history line, saves, and returns the item):
  - `class TransitionError(Exception)`, with `.message` holding user-facing text.
  - `add_to_catalog(catalog, entity, user) -> CatalogItem`: pending = master copy, status `curation_required`, line `Added to catalog`. Raises `TransitionError` if the row exists or `entity.is_active` is False.
  - `start_curation(item, user, comment='', expected_status=None)`: `curation_required → in_curation`, stamps `curation_started_*`, line `Curation Required → In Curation`.
  - `return_to_required(item, user, comment='', expected_status=None)`: `in_curation → curation_required`.
  - `curate(item, user, comment='', agree_publication_disclaimer=False, expected_status=None)`: `in_curation → version_curated`. Pending replaces live, pending is cleared, stamps `curated_*`. If `approved_public` and not `agree_publication_disclaimer`, clears public (with its own line `Approved Public cleared (new version released internally)`).
  - `withdraw_curation(item, user, comment='', expected_status=None)`: requires `has_live`. Clears public. No pending → live moves to pending and status becomes `in_curation`. With pending → live is dropped and status is unchanged.
  - `set_approved_public(item, user, agree_publication_disclaimer: bool)`: requires `status == 'version_curated'` and the agreement. Stamps `published_*`.
  - `clear_approved_public(item, user, comment='')`.
  - `update_pending_metadata(item, metadata: dict, user)`: requires `has_pending`. Doesn't touch the fingerprint (the fingerprint describes the master source), and adds no history line.
  - `master_changed(item) -> bool`: True iff `item.entity.is_active` and the master fingerprint differs from (pending fp if pending else live fp) and from `dismissed_fingerprint`.
  - `pull_in(item, user)`: requires an active master. Pending = fresh master copy, status `curation_required`, clears `dismissed_fingerprint`. Line: `Pulled in master update` + ` (replaced pending)` when it replaced one.
  - `discard_pending(item, user, comment)`: requires `has_live` and a non-empty comment. `dismissed_fingerprint = pending_fingerprint`, pending cleared, status `version_curated`.
  - `archive(item, user)` and `restore(item, user)`.
  - `append_history(item, user_or_none, action: str, comment: str = '') -> None`. Doesn't save.
  - `expected_status`: when given and the re-read status differs, raises `TransitionError("This item changed since you opened it. Reload and try again.")`.
  - Illegal moves raise `TransitionError` naming the requirement. For example, `curate` from `curation_required` gives "Move it to In Curation first."

- [ ] **Step 1: Write the failing tests** in `test_lifecycle.py`. Each test asserts the resulting `status`, `live_metadata`, `pending_metadata` and fingerprints, and that `note.splitlines()[-1]` contains the action text:
  - `test_add_to_catalog_copies_master_into_pending`
  - `test_add_to_catalog_twice_raises`
  - `test_add_retired_master_raises`
  - `test_start_then_curate_releases_pending_as_live`
  - `test_curate_from_curation_required_raises_skip_error`
  - `test_return_to_required_from_in_curation`
  - `test_curate_public_item_without_agreement_clears_public`
  - `test_curate_public_item_with_agreement_keeps_public`
  - `test_withdraw_without_pending_moves_live_to_pending_in_curation`
  - `test_withdraw_with_pending_drops_live_keeps_pending_status`
  - `test_withdraw_clears_approved_public`
  - `test_set_public_requires_version_curated_and_agreement`
  - `test_master_changed_false_after_copy_true_after_master_edit`
  - `test_master_changed_false_for_retired_master`
  - `test_pull_in_replaces_pending_and_resets_status`
  - `test_pull_in_on_live_only_item_keeps_live`
  - `test_discard_pending_requires_live_and_comment`
  - `test_discard_pending_hides_notice_until_master_changes_again`: after discard `master_changed` is False, and after another master edit it's True.
  - `test_archive_restore_round_trip_preserves_status_and_public`
  - `test_transition_rejects_stale_expected_status`
  - `test_invariant_holds_after_every_transition`: a helper asserts `(pending_metadata is None) == (status == 'version_curated')` and `status != 'version_curated' or live_metadata is not None` after each call.
  - `test_history_is_append_only_and_formatted`: a regex on the Global Constraints format.
- [ ] **Step 2: Run them and confirm they fail.** Run `... test pipes.catalog.tests.test_lifecycle ...`. Expected: ImportError.
- [ ] **Step 3: Implement `lifecycle.py`** per the Interfaces block.
- [ ] **Step 4: Run them and confirm they pass.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(catalog): add CatalogItem lifecycle service (ADR 0029 §2-§6)`

### Task 3: Visibility and permission module

**Files:**
- Create: `pipes/catalog/helpers/visibility.py`, `pipes/catalog/tests/test_visibility.py`

**Interfaces:**
- Consumes: Task 1 fields, the existing `get_visible_catalogs`, `user_can_curate`, `user_can_curate_group`, `user_can_curate_ungrouped` and `user_has_role_on_object`.
- Produces:
  - `bound_catalog_ids(user) -> set[int]`: catalogs reached via a URB or GRB on the `Catalog`, any of its `CatalogGroup`s, or its `CatalogUngroupedScope`. Public-only access isn't included.
  - `is_catalog_admin(user, catalog) -> bool`: superuser or `user_has_role_on_object(user, catalog, min_level=5)`.
  - `user_can_curate_item(user, item) -> bool`: `user_can_curate(user, item.catalog)`, else `user_can_curate_group(user, item.group)` if the item has a group, else `user_can_curate_ungrouped(user, item.catalog)`.
  - `can_see_pending(user, item) -> bool`: superuser, `user_can_curate_item`, or `is_catalog_admin(user, item.catalog)`.
  - `live_items(user, kind=None, catalog=None) -> QuerySet[CatalogItem]`: `catalog__isnull=False`, `archived=False`, `live_metadata__isnull=False`.
    - Anonymous: adds `catalog__is_public=True, approved_public=True`.
    - Logged-in non-superuser: adds `catalog__in=get_visible_catalogs(user)`.
  - `status_visible_items(user, kind=None, catalog=None) -> QuerySet[CatalogItem]`: `live_items` ∪ non-archived rows with no live copy whose `catalog_id` is in `bound_catalog_ids(user)`. Superuser: all non-archived.
  - `archived_items(user, catalog) -> QuerySet`: only for `is_catalog_admin` or `user_can_curate_any_scope(user, catalog)`, else `.none()`.
  - `user_can_see_master(user, entity) -> bool`: superuser, or any URB/GRB on the `Entity`.
  - `user_can_edit_master(user, entity) -> bool`: `entity.is_active` and (superuser or `user_has_role_on_object(user, entity, min_level=3)`).
  - `visible_masters(user, kind) -> QuerySet[Entity]`: `kind=kind`, and either active with an Entity binding, or `pk__in` the entity ids of `status_visible_items(user, kind)`. Superuser: all of that kind.
  - `catalog_chips(entity, user) -> list[dict]`: one dict per `status_visible_items(user).filter(entity=entity)` row, with keys `item_id`, `catalog_id`, `catalog_name`, `status`, `status_label`, `approved_public`, `archived`, `has_pending_update`. Ordered by catalog name.

- [ ] **Step 1: Write the failing tests** in `test_visibility.py`, using a matrix fixture: catalog P (public) and catalog Q (private); items with live+public, live only, pending only, and archived; users anon, logged-in-unbound, Q-viewer (bound Viewer), Q-group-curator, Q-catalog-admin, master owner, superuser.
  - `test_anonymous_sees_only_public_catalog_live_approved_items`
  - `test_logged_in_unbound_sees_live_in_public_catalog_only`
  - `test_bound_viewer_sees_status_only_rows_but_not_in_live_items`
  - `test_public_catalog_membership_alone_never_reveals_status_only_rows`
  - `test_archived_excluded_everywhere_except_archived_items`
  - `test_can_see_pending_true_for_scope_curator_and_catalog_admin_false_for_viewer_and_owner`
  - `test_group_curator_cannot_curate_ungrouped_or_other_group_item`
  - `test_admin_is_not_curator`
  - `test_master_content_visible_only_to_entity_bound`
  - `test_edit_master_requires_editor_and_active`
  - `test_visible_masters_includes_unbound_via_visible_copy`
  - `test_catalog_chips_hides_catalogs_user_cannot_see`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement `visibility.py`.**
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog): add live/pending visibility and permission helpers (ADR 0029 §7-§8)`

### Task 4: Data migration 0012 and dry-run report

**Files:**
- Create: `pipes/catalog/helpers/legacy_migration.py`, `pipes/catalog/migrations/0012_split_shared_catalog_items.py`, `pipes/catalog/management/__init__.py`, `pipes/catalog/management/commands/__init__.py`, `pipes/catalog/management/commands/catalog_migration_report.py`, `pipes/catalog/tests/test_legacy_migration.py`

**Interfaces:**
- Consumes: `metadata_fingerprint`.
- Produces:
  - `@dataclass MigrationReport` with fields:
    - `items_before`, `items_after`, `rows_created`, `orphans_dropped`: int
    - `status_before: Counter`, `status_after: Counter`
    - `multi_group_items: list[tuple[int, int, list[int]]]` (item pk, catalog pk, group pks)
    - `duplicate_pairs: list[tuple[int, int, list[int]]]` (catalog pk, entity pk, item pks)
    - `public_without_curated: list[int]`
    - `cross_catalog_groups: list[tuple[int, int]]`
    - a `lines() -> list[str]` method
  - `migrate_shared_items(apps, report: MigrationReport) -> None`. Uses only `apps.get_model(...)` historical models and implements §13 step 2 exactly. Additional rules:
    - A missing `CatalogCurationItem` row is treated as `uncurated`.
    - Empty or missing metadata is copied as `{}`.
    - Groups are considered only if `group.catalog_id == catalog.pk`. Others are recorded in `cross_catalog_groups` and ignored.
    - The history line is `f"{date} · system · Migrated from shared catalog item #{old_pk}"`.
  - `reverse_shared_items(apps, schema_editor)`: §13 "Reverse" (best effort).
  - Migration 0012: `RunPython(forward, reverse_shared_items)`, where `forward = lambda apps, se: migrate_shared_items(apps, MigrationReport())`.
  - The command `catalog_migration_report` runs `migrate_shared_items(django.apps.apps, report)` inside `transaction.atomic()`, prints `report.lines()`, then raises a private exception to roll back. It must be run while 0011 is applied and 0012 is not (it exits with a clear error otherwise: "Apply migrations up to catalog 0011 first: manage.py migrate catalog 0011").

- [ ] **Step 1: Write the failing tests** in `test_legacy_migration.py`. They call `migrate_shared_items(django.apps.apps, report)` on fixtures built with the *old* structures (`Catalog.items.add`, `CatalogCurationItem`, `CatalogGroup.items`), which still exist in Phase A:
  - `test_single_catalog_item_keeps_pk_and_maps_status`: for each of the three old statuses, the new status and metadata slot match the §13 table.
  - `test_multi_catalog_item_splits_into_one_row_per_catalog_with_own_status`
  - `test_orphan_item_row_deleted_entity_kept`
  - `test_approved_public_copied_only_to_curated_rows`
  - `test_public_without_any_curated_catalog_is_reported_and_cleared`
  - `test_missing_curation_row_treated_as_uncurated`
  - `test_first_group_by_order_kept_and_multi_group_reported`
  - `test_group_from_other_catalog_ignored_and_reported`
  - `test_duplicate_catalog_entity_pair_keeps_newest_and_merges_notes`
  - `test_empty_metadata_does_not_error`
  - `test_note_combines_item_and_curation_notes_plus_migration_line`
  - `test_report_counts_match`: `items_after == items_before - orphans_dropped + rows_created`.
  - `test_dry_run_command_writes_nothing`: call the command via `call_command`, then assert `CatalogItem.objects.filter(catalog__isnull=False).count() == 0`. (In the test DB 0012 has already run on empty tables, so the command is invoked with a `--skip-migration-check` flag that exists for tests only.)
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** `legacy_migration.py`, the 0012 migration (dependency `('catalog', '0011_catalogitem_per_catalog_fields')`) and the command.
- [ ] **Step 4: Run them and confirm they pass,** then run the migration chain both ways. Run `docker compose exec app python manage.py migrate catalog 0010 --settings pipes.settings.local && docker compose exec app python manage.py migrate --settings pipes.settings.local`. Expected: both complete with no traceback.
- [ ] **Step 5: Commit.** `feat(catalog): add data migration splitting shared catalog items + dry-run report (ADR 0029 §13)`

---

## Phase B: Switch surfaces

The rules below apply to every Phase B task. Read only new fields (`catalog`, `group`, `live_metadata`, `pending_metadata`, `status`) through `visibility.py`, write only through `lifecycle.py`, and never use `Catalog.items`, `CatalogGroup.items`, `CatalogCurationItem` or `entity_version`. Rewrite each touched test module on `factories.py`.

### Task 5: Shared curation partials and template tags

**Files:**
- Create: `partials/curation-stepper.html`, `partials/curation-whats-next.html`, `partials/curation-history.html`
- Modify: `pipes/catalog/templatetags/catalog_tags.py`
- Test: `pipes/catalog/tests/test_catalog_tags.py` (create)

**Interfaces:**
- Produces:
  - Filter `status_label(value: str) -> str` (from `CatalogItem.Status`), and filter `status_badge_class(value) -> str` returning `k-status-required` / `k-status-in-curation` / `k-status-curated`. The colors come from the existing ADR 0012 badge palette: grey `#626D72`, blue `#0079C2`, green `#7DA544`.
  - Filter `history_lines(note: str) -> list[str]`: non-empty lines, newest first.
  - `stepper_steps(item) -> list[dict]` in `pipes/catalog/helpers/lifecycle.py`. Five dicts with keys `key`, `label`, `state` (`done` / `current` / `todo` / `optional`), `actor`, `at`, in the order Version Initialized (actor = entity `created_by`), Curation Required (`created_by` / `created_at`), In Curation, Version Curated, Approved Public.
  - `whats_next(item, user) -> dict | None` in `lifecycle.py`, with keys `role` (`curator` / `admin` / `owner`), `message`, `requirements: list[str]`, `waiting_on: list[str]`. Returns `None` for a plain viewer. The copy follows §9 verbatim.
  - `blocked_actions(item, user) -> list[dict]` in `lifecycle.py`: each `{action, label, reason}` for an action the user's role could take but the current state blocks. For example: `{'action': 'approve_public', 'label': 'Approve Public', 'reason': 'Requires Version Curated'}`.

- [ ] **Step 1: Write the failing tests:**
  - `test_stepper_marks_current_step_and_actors`
  - `test_whats_next_curator_message_lists_requirements`
  - `test_whats_next_admin_lists_waiting_curators`
  - `test_whats_next_owner_message`
  - `test_whats_next_none_for_plain_viewer`
  - `test_blocked_approve_public_reason_when_not_curated`
  - `test_history_lines_newest_first`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the helpers, tags and the three partials.** The partials take `item`, `steps`, `whats_next`, `blocked`. They're read-only markup with no forms.
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog): add curation stepper, what's-next, history partials`

### Task 6: Catalog item page (GET)

**Files:**
- Create: `pipes/catalog/views/CatalogItemDetailView.py`, `pipes/catalog/templates/catalog-item-detail.html`, `pipes/catalog/tests/test_catalog_item_detail_view.py`
- Modify: `pipes/catalog/urls.py` (lines 218, 222: point `mycatalog_model_detail` / `mycatalog_dataset_detail` at `CatalogItemDetailView.as_view()` with `{'kind': ...}`), `pipes/catalog/views/__init__.py`
- Delete: `CatalogModelDetailView.py`, `CatalogDatasetDetailView.py`, `catalog-model-detail.html`, `catalog-dataset-detail.html`, `test_catalog_model_detail_view.py`, `test_catalog_dataset_detail_view.py`

**Interfaces:**
- Consumes: Task 3 `status_visible_items`, `can_see_pending`, `user_can_curate_item`, `is_catalog_admin`. Task 2 `master_changed`. Task 5 helpers. The existing `build_metadata_sections`, `build_team_contact_sections`, `get_catalog_schema_class`, `get_kind_label`, and the partials `catalog-item-publication-status.html` and `catalog-item-team-contacts.html`.
- Produces: `CatalogItemDetailView.get(request, pk, kind)`. It resolves `get_object_or_404(status_visible_items(user, kind), pk=pk)`, plus archived items for those allowed by `archived_items`. Context keys:
  - `item`, `entity`, `catalog`, `kind_label`, `is_public_view`
  - `live_sections` (from `live_metadata`, or `None`)
  - `pending_sections` (only when `can_see_pending`, else absent)
  - `steps`, `whats_next`, `blocked`
  - `master_changed` (only when `can_see_pending`)
  - `master_diff: list[{'field', 'catalog', 'master'}]` (top-level keys whose values differ)
  - `can_curate`, `is_admin`
  - `master_retired = not entity.is_active`
  - `master_url` (only when `user_can_see_master`)
  - For curators: `identity_fields` and `metadata_fields` from `build_metadata_form_fields(item.pending_metadata, schema_class)`, plus `pending_fingerprint`.
  - The anonymous layout keeps `left_sidebar_hidden` / `right_sidebar_hidden` and the public-catalog back link (now simply `item.catalog`).

- [ ] **Step 1: Write the failing tests:**
  - `test_anonymous_can_view_public_live_item_and_sees_no_pending`
  - `test_anonymous_404_for_live_but_not_public`
  - `test_bound_viewer_sees_status_only_page_without_metadata`: the response contains "Curation Required" and doesn't contain a pending field value.
  - `test_unbound_logged_in_404_for_status_only_item`
  - `test_curator_sees_pending_form_and_master_changed_notice_with_diff`
  - `test_admin_non_curator_sees_pending_readonly_and_waiting_on_message`
  - `test_retired_master_shows_badge_and_hides_pull_in`
  - `test_unsynced_family_renders_with_fallback_display`
  - `test_existing_url_name_resolves_to_catalog_item_page`: `reverse('mycatalog_model_detail', kwargs={'pk': item.pk})` returns 200.
  - `test_dataset_kind_page_renders`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement the view and template.** The template reuses the Task 5 partials and the two existing publication/team partials, and renders the curator form shell posting to `catalog_item_action` (Task 7). Delete the old detail views, templates and tests.
- [ ] **Step 4: Run the new tests plus `pipes.catalog`.** Modules not yet switched may still fail only where they `reverse` the deleted views. Fix those references in the same step by pointing them at the same URL names, which are unchanged.
- [ ] **Step 5: Commit.** `feat(catalog): unified catalog item page with stepper and live/pending views (ADR 0029 §9)`

### Task 7: Catalog item actions (POST) and the removal of Edit/Curate

**Files:**
- Create: `pipes/catalog/views/CatalogItemActionView.py`, `pipes/catalog/views/CatalogLegacyRedirectView.py`, `pipes/catalog/tests/test_catalog_item_action_view.py`
- Modify: `pipes/catalog/urls.py`, `pipes/catalog/helpers/public_approval_email.py`
- Delete: `CatalogItemEditView.py`, `CatalogItemCurateView.py`, `catalog-item-edit.html`, `catalog-item-curate.html`, `test_catalog_curation.py`, and the `CatalogItemCurateView*` classes in `test_catalog_curator_role.py`. Re-express `test_catalog_item_public_approval.py` and `test_catalog_item_public_approval_email.py` against the new action view.

**Interfaces:**
- Consumes: the Task 2 lifecycle functions, Task 3 `user_can_curate_item`, the existing `apply_metadata_form_submission`, `validate_required_non_empty_fields` and `BaseValidator`.
- Produces:
  - Route `path('catalog/items/<int:pk>/action/', CatalogItemActionView.as_view(), name='catalog_item_action')`. POST only, curator-gated (403 otherwise).
  - POST fields:
    - `action` ∈ `save` | `start` | `return` | `curate` | `withdraw` | `approve_public` | `clear_public` | `pull_in` | `discard`
    - `expected_status` (required)
    - `pending_fingerprint` (required when pending exists)
    - `comment`, `agree_publication_disclaimer`
    - the metadata form fields (applied to pending first for `save` / `start` / `return` / `curate`)
  - On `TransitionError` or a validation error, the response re-renders `catalog-item-detail.html` with `error`. On success it redirects to the item page with a success message.
  - On a successful `approve_public`, or a `curate` that keeps public, it calls `send_public_approval_email(request, item)`. Its signature becomes `(request, item) -> bool`, and it reads `item.catalog`, `item.live_metadata` and `item.group`.
  - Legacy redirects (`CatalogLegacyRedirectView`, a permanent 301), keeping the old URL names so existing `{% url %}` calls keep resolving:
    - `catalog/models/<pk>/edit/` (`mycatalog_model_edit`) and `catalog/datasets/<pk>/edit/` (`mycatalog_dataset_edit`) → the item page
    - `catalogs/<catalog_pk>/items/<pk>/curate/` (`catalog_item_curate`) → the item page

- [ ] **Step 1: Write the failing tests:**
  - `test_non_curator_post_forbidden`
  - `test_admin_non_curator_post_forbidden`
  - `test_save_updates_pending_only_not_live_not_master`
  - `test_start_then_curate_flow_releases_live`
  - `test_curate_skipping_in_curation_shows_error`
  - `test_approve_public_requires_disclaimer`
  - `test_approve_public_sends_email_once`
  - `test_email_failure_does_not_block_save`
  - `test_pull_in_replaces_pending`
  - `test_discard_requires_comment`
  - `test_withdraw_clears_public`
  - `test_post_with_stale_pending_fingerprint_is_rejected`
  - `test_post_with_stale_expected_status_is_rejected`
  - `test_invalid_metadata_rerenders_with_validation_errors`
  - `test_unsynced_family_save_refused_with_sync_message`
  - `test_group_curator_cannot_act_on_other_group_item`
  - `test_legacy_edit_url_redirects_301_to_item_page`
  - `test_legacy_curate_url_redirects_301_to_item_page`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the view and redirects, update `public_approval_email.py`, and delete the old views, templates and tests.
- [ ] **Step 4: Run the new tests plus `pipes.catalog`.** Expected: PASS, except modules owned by later tasks, which are listed in each later task.
- [ ] **Step 5: Commit.** `feat(catalog): single curation action endpoint; retire Edit/Curate views (ADR 0029 §2-§4, §9)`

### Task 8: Master page, master edit, retire/delete

**Files:**
- Create: `CatalogMasterDetailView.py`, `CatalogMasterEditView.py`, `CatalogMasterDeleteView.py`, `catalog-master-detail.html`, `catalog-master-edit.html`, `pipes/catalog/tests/test_catalog_master_views.py`
- Modify: `pipes/catalog/urls.py`
- Delete: `CatalogModelDeleteView.py`, `CatalogDatasetDeleteView.py` and their routes (`mycatalog_model_delete`, `mycatalog_dataset_delete`)

**Interfaces:**
- Consumes: Task 3 `user_can_see_master`, `user_can_edit_master`, `catalog_chips`. The existing schema-driven form helpers, `collaborators_context(request, entity, add_url_name='entity_access_group_add', revoke_url_name='entity_access_group_revoke')` and `build_catalog_item_record_info`. That last function's signature becomes `(entity, source_configs, config_url_name=None, user=None)`, reading `entity.created_*` and `current_version.updated_*`, with no `published`.
- Produces routes:
  - `catalog/models/master/<int:entity_pk>/` `mycatalog_model_master`
  - `.../edit/` `mycatalog_model_master_edit`
  - `.../delete/` `mycatalog_model_master_delete` (POST)
  - The same three for `datasets` (`mycatalog_dataset_master*`), with views taking `kind` via kwargs.
- Behavior:
  - Detail: 404 if the kind doesn't match, or if the user isn't entity-bound **and** has no `catalog_chips`. Context has `entity`, `chips`, `can_see_content`, `can_edit`, and `sections` (only if `can_see_content`), plus the collaborators panel (only if `can_see_content`) and `master_retired`.
  - Edit: GET/POST gated by `user_can_edit_master` (otherwise 404 for a retired master, 403 for others). POST updates `current_version.metadata` in place and stamps `updated_by`, validated like Task 7.
  - Delete: Admin (level 5) on the Entity. If `CatalogItem.objects.filter(entity=entity).exists()` (archived included), it sets `is_active=False`, appends `Master retired` to every copy's history via `append_history`, and shows the message "Retired. N catalogs still hold a copy." Otherwise it deletes the `EntityVersion`s and the `Entity`. It redirects to the kind's list page.

- [ ] **Step 1: Write the failing tests:**
  - `test_owner_sees_master_content_and_catalog_chips`
  - `test_non_bound_viewer_sees_name_and_chips_only`
  - `test_stranger_without_visible_copy_404`
  - `test_editor_can_edit_master_in_place_no_new_version`: `EntityVersion.objects.filter(entity=e).count() == 1`.
  - `test_viewer_cannot_edit_master`
  - `test_catalog_admin_without_entity_binding_cannot_edit_master`
  - `test_edit_master_does_not_change_catalog_copies`
  - `test_delete_master_in_a_catalog_retires_and_keeps_copies`
  - `test_delete_master_in_no_catalog_hard_deletes`
  - `test_retired_master_edit_404`
  - `test_unsynced_family_master_edit_refused`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the views, templates and routes, and delete the old delete views.
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog): master item page, in-place edit, retire-on-delete (ADR 0029 §4-§5, §9)`

### Task 9: Add, remove, archive and restore items in a catalog

**Files:**
- Create: `CatalogItemAddView.py`, `CatalogItemRemoveView.py`, `CatalogItemRestoreView.py`, `partials/catalog-item-remove-modal.html`, `pipes/catalog/tests/test_catalog_item_add_remove_views.py`
- Modify: `pipes/catalog/urls.py`

**Interfaces:**
- Consumes: Task 2 `add_to_catalog`, `archive`, `restore`. Task 3 `is_catalog_admin`, `user_can_see_master`.
- Produces routes (POST, catalog-Admin only, else 403):
  - `catalogs/<int:pk>/items/add/` `catalog_item_add`: `entity_ids` (multi). Each id must be an active catalog-kind `Entity` for which `user_can_see_master` is true, else 404 for the whole request with no partial writes. Optional `group_id` must belong to this catalog.
  - `catalogs/<int:pk>/items/<int:item_pk>/remove/` `catalog_item_remove`: the item must have `catalog_id == pk` (else 404), and `mode` ∈ `delete` | `archive` | `delete_permanently`.
    - `delete` is allowed only when `not item.has_live` (and `curated_at` is null).
    - `delete_permanently` requires `confirm_name == item.entity.name`.
    - An item that has ever had a live copy can't use `delete`. The response says "Choose Archive or Delete permanently."
  - `catalogs/<int:pk>/items/<int:item_pk>/restore/` `catalog_item_restore`.
- The modal partial takes `item` and renders the §5 dialog: what's at stake (`curated_by/at`, `published_by/at`), Archive as the default, a typed-name confirmation, and the "Withdraw public approval" pointer linking to the item page.

- [ ] **Step 1: Write the failing tests:**
  - `test_admin_adds_visible_master_creates_curation_required_item`
  - `test_non_admin_add_forbidden`
  - `test_curator_add_forbidden`
  - `test_add_entity_admin_cannot_see_is_404_and_writes_nothing`
  - `test_add_retired_master_rejected`
  - `test_add_group_from_other_catalog_404`
  - `test_simple_delete_allowed_for_never_curated`
  - `test_simple_delete_refused_for_previously_curated`
  - `test_archive_hides_item_from_live_items`
  - `test_restore_brings_back_exact_state`
  - `test_permanent_delete_requires_typed_name`
  - `test_remove_item_from_other_catalog_404`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the views, routes and modal partial.
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog): catalog-admin add/remove/archive/restore items (ADR 0029 §5, §7)`

### Task 10: Manage page (overview) and the narrowed CatalogUpdateView

**Files:**
- Create: `partials/curation-overview.html`
- Modify: `pipes/catalog/views/CatalogDetailView.py`, `pipes/catalog/views/CatalogUpdateView.py`, `pipes/catalog/templates/catalog-detail.html`
- Test: rewrite `pipes/catalog/tests/test_catalog_detail_view.py` and `test_catalog_update_view.py`

**Interfaces:**
- Consumes: Task 3 (`status_visible_items`, `archived_items`, `can_see_pending`, `is_catalog_admin`, the curate scope functions), Task 2 `master_changed`, Task 9 routes, and Task 5 tags.
- Produces:
  - `CatalogDetailView` builds its sections from `CatalogItem.objects.filter(catalog=catalog)` by `group_id`, keeping today's three visibility tiers. A plain viewer gets `live_items` plus status-only rows per §8. Context gains:
    - `overview = {'curation_required': n, 'in_curation': n, 'version_curated': n, 'approved_public': n, 'archived': n, 'master_changed': n}`, counted over what the viewer can see.
    - `archived` (list, from `archived_items`)
    - `add_picker_masters` (Admins only): `visible_masters` where `user_can_see_master` and active, minus entities already in this catalog
    - `status_filter`: `?stage=` ∈ the overview keys
    - `item.has_pending_update` and `item.master_changed` annotations on each card
  - Overview counts link to `?stage=<key>`. The section filter is `?section=<group_id|ungrouped|all>`. The "How curation works here" legend collapses with Alpine, and its collapsed state lives in `localStorage` key `pipes.curationLegend.collapsed` (wrapped in try/catch).
  - `CatalogUpdateView.post` keeps catalog metadata, `is_public`, group create/rename/delete, and group assignment. Assignment posts `group_<gid>_items` (CatalogItem pks) and sets `item.group`. Any pk not in `CatalogItem.objects.filter(catalog=catalog)` is ignored (the IDOR guard). It no longer adds or removes items: `ungrouped_items` only means "clear group." Deleting a group sets its items' `group=None`.
  - The template drops the old item-picker-into-M2M JS. The picker now posts to `catalog_item_add`, item remove buttons open the Task 9 modal, item cards link to the item page (no curate pencil URL), and the curation overview partial is included at the top.

- [ ] **Step 1: Rewrite the tests:**
  - `test_overview_counts_match_viewer_visibility`
  - `test_stage_filter_limits_cards`
  - `test_plain_viewer_never_sees_pending_values`
  - `test_scoped_curator_sees_only_own_sections`
  - `test_admin_sees_archived_section`
  - `test_viewer_does_not_see_archived_section`
  - `test_master_changed_count_and_card_marker`
  - `test_picker_lists_only_masters_admin_can_see_and_not_already_added`
  - `test_update_assigns_group_by_fk`
  - `test_update_ignores_item_pk_from_other_catalog`
  - `test_update_ignores_group_from_other_catalog`
  - `test_update_does_not_add_or_remove_items`
  - `test_deleting_group_ungroups_its_items`
  - `test_hidden_is_public_input_value_matches_catalog`: kept from the ADR 0012 addendum regression.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** the view, template and partial changes.
- [ ] **Step 4: Run them and confirm they pass.** Then start the app with `docker compose up` and check `/catalogs/<pk>/` in a browser as an Admin, a scoped Curator and a plain viewer: the overview, filters, legend collapse, add picker, remove modal and archive/restore.
- [ ] **Step 5: Commit.** `feat(catalog): Manage page curation overview; group assignment via FK (ADR 0029 §9)`

### Task 11: Models/Datasets lists, landing page, catalogs list, Browse, Examples

**Files:**
- Modify: `CatalogModelListView.py`, `CatalogDatasetListView.py`, `catalog-model-list.html`, `catalog-dataset-list.html`, `MyCatalogView.py`, `mycatalog.html`, `CatalogListView.py`, `CatalogBrowseView.py`, `catalog-browse.html`, `CatalogExamplesView.py`
- Test: rewrite `test_catalog_model_list_view.py`, `test_catalog_dataset_list_view.py`, `test_catalog_view.py`, `test_catalog_list_view.py`, `test_catalog_browse_view.py`, `test_catalog_examples_view.py`

**Interfaces:**
- Consumes: Task 3 `visible_masters`, `catalog_chips`, `live_items`, `status_visible_items`, `user_can_see_master`.
- Produces:
  - Model/Dataset lists:
    - **Logged in:** `entries` = masters from `visible_masters(user, kind)`, each with `.chips = catalog_chips(entity, user)` and `.link_url`. The link goes to the master page, or straight to the copy's item page when the user isn't entity-bound and exactly one chip is visible. Type/format filters and `?q=` match the master metadata for entity-bound users and otherwise the live metadata of a visible copy.
    - **Anonymous:** `entries` = rows of `live_items(AnonymousUser, kind)` with `.catalog` and a link to the item page.
    - `configs_in_flight` is unchanged.
  - `MyCatalogView`: counts and recents come from `live_items(user, kind)`.
  - `CatalogListView`: per-catalog item count = `live_items(user, catalog=c).count()`.
  - `CatalogBrowseView`: sections built from `status_visible_items(user, catalog=catalog)` grouped by `group_id`. Status-only rows render as status cards without metadata. `?q=` and type filters use `live_metadata` only.
  - `CatalogExamplesView`: iterates `live_items(user, 'catalog_model', catalog=catalog)` and walks `item.live_metadata`. The `detail_viewable` flag is True for every row, since every live row is viewable by construction.

- [ ] **Step 1: Rewrite the tests:**
  - `test_logged_in_list_shows_one_row_per_master_with_chips`
  - `test_row_links_to_copy_when_not_entity_bound_and_single_chip`
  - `test_anonymous_list_shows_one_row_per_public_copy_with_catalog_name`
  - `test_search_never_matches_pending_content`
  - `test_landing_counts_live_only`
  - `test_catalog_list_counts_live_items`
  - `test_browse_status_only_row_has_no_metadata`
  - `test_browse_search_ignores_pending`
  - `test_examples_ignore_pending_and_archived`
  - `test_examples_only_this_catalog`
  - Re-express every existing Examples facet test on factories.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog): lists, browse, examples read live copies; master rows with chips (ADR 0029 §9-§10)`

### Task 12: REST API

**Files:**
- Modify: `pipes/catalog/serializers.py`, `apis/CatalogItemListAPI.py`, `apis/CatalogItemsAPI.py`, `apis/CatalogItemDetailAPI.py`, `apis/CatalogDetailAPI.py` (`item_count`), `apis/CatalogListAPI.py` (if it touches items)
- Test: rewrite `pipes/catalog/tests/test_catalog_api.py`

**Interfaces:**
- Consumes: Task 3 `status_visible_items`, `live_items`, `can_see_pending`.
- Produces:
  - `CatalogItemSlimSerializer` fields: `['id', 'catalog', 'kind', 'family', 'name', 'description', 'status', 'approved_public', 'has_pending_update', 'created_at']`. `catalog` is `{id, name}`. `name` / `description` come from `live_metadata`, falling back to `entity.name` / `''`.
  - `CatalogItemFullSerializer` adds `['note', 'group', 'metadata']`, where `metadata = live_metadata` (`null` for status-only rows).
  - `has_pending_update` = `item.has_pending and item.has_live`.
  - Querysets come from `status_visible_items(user, kind, catalog)`. `?status=` must be one of the three values (else 400 `invalid_status`). `?q=` filters `live_metadata__icontains`.
  - `CatalogDetailSerializer.item_count` = `live_items(request.user, catalog=obj).count()` (the serializer receives `context={'request': request}`).
  - The drf-spectacular parameter descriptions are updated to the new status values.

- [ ] **Step 1: Rewrite the tests:**
  - `test_item_list_one_row_per_catalog_copy_with_catalog_field`
  - `test_metadata_is_live_copy_never_pending`
  - `test_status_only_row_has_null_metadata_for_bound_viewer`
  - `test_anonymous_sees_only_public_approved_live`
  - `test_status_filter_new_values`
  - `test_invalid_status_400`
  - `test_q_search_ignores_pending`
  - `test_catalog_items_endpoint_group_field_from_fk`
  - `test_detail_404_for_item_user_cannot_see`
  - `test_swagger_schema_generates`: `GET /api/schema/` returns 200.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(catalog-api): per-catalog item rows, live metadata, new status values (ADR 0029 §11)`

### Task 13: Assistant tool and the curator notification email

**Files:**
- Modify: `pipes/assistant/tools/catalog.py`, `pipes/catalog/helpers/notify.py`, `catalog-curation-notify-email-body.txt`, the four `*NotifyCurators*View.py` files
- Test: `pipes/assistant/tests/test_tools.py` (catalog cases), rewrite `pipes/catalog/tests/test_catalog_notify_curators.py`

**Interfaces:**
- Consumes: Task 3 `live_items`; Task 2 `master_changed`.
- Produces:
  - `search_catalog(user, query='', kind='catalog_model', family='default')` iterates `live_items(user, kind)` filtered by `entity__family`, matches `query` against `live_metadata`, and includes `catalog.name` in each result line. The URL is built with `reverse('mycatalog_model_detail' | 'mycatalog_dataset_detail', kwargs={'pk': item.pk})`.
  - `notify.NotifyItem.curation_item` becomes `NotifyItem.item: CatalogItem`, with a new `reason: str` ∈ `'pending' | 'master_changed'`.
  - `_qualifying_items(catalog) -> list[tuple[CatalogItem, str]]` covers non-archived items in this catalog with `has_pending`, or with `master_changed(item)`. "Version Curated without public" is excluded.
  - `resolve_curator_notifications(catalog, *, scope=None)` drops the `require_public_approval` parameter. Scope matching uses `item.group_id` / `group IS NULL`.
  - `send_notification_email(request, catalog, notification)` drops its `require_public_approval` argument. The email body flags `master_changed` items as "Update available to pull in."

- [ ] **Step 1: Write and rewrite the tests:**
  - `test_search_catalog_returns_live_copies_with_catalog_name`
  - `test_search_catalog_never_returns_pending_text`
  - `test_notify_includes_pending_and_master_changed`
  - `test_notify_excludes_curated_not_public`
  - `test_notify_excludes_archived`
  - `test_notify_scope_group_uses_item_group_fk`
  - `test_notify_dedupes_multi_scope_curator`
  - `test_email_body_flags_update_available`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and confirm they pass:** `... test pipes.catalog.tests.test_catalog_notify_curators pipes.assistant ...`
- [ ] **Step 5: Commit.** `feat(catalog): assistant + curator notify read per-catalog items (ADR 0029 §10, §12)`

### Task 14: Config ingestion creates masters only

**Files:**
- Modify: `pipes/config/views/ConfigRecordUpdateView.py` (`_ingest_catalog_items`, its call site around line 872, the `catalog` param handling), `pipes/config/apis/ConfigSubmitAPI.py`, and the config-record templates that render a catalog picker (find them with `grep -rn "name=\"catalog\"" pipes/config/templates`)
- Test: rewrite `pipes/catalog/tests/test_config_intake.py`; update the `pipes/config/tests` cases that pass `catalog`

**Interfaces:**
- Produces:
  - `_ingest_catalog_items(validator, record, kind, family, user) -> list[int]`, with the `catalog=` parameter removed. It creates `Entity`, `EntityVersion` (v1, current) and an Admin URB, adds to `record.entities`, and creates no `CatalogItem`.
  - The submit success message becomes `f'Config submitted. {total} catalog {kind_label}{"" if total == 1 else "s"} created. A catalog Admin can now add {"it" if total == 1 else "them"} to a catalog.'`
  - `ConfigSubmitAPI` ignores, then rejects, a `catalog` field with 400 `{"error": "catalog_param_removed", "message": "Items are no longer attached to a catalog at submission. Ask a catalog Admin to add them."}`. The response key `catalog_items` becomes `entities` (a list of Entity pks).
  - `cli/README.md` and `cli/main.py` are updated if they send or read `catalog` / `catalog_items` (check with `grep -rn "catalog" cli/`).

- [ ] **Step 1: Write the failing tests:**
  - `test_web_submit_creates_master_and_no_catalog_item`
  - `test_api_submit_with_catalog_field_400`
  - `test_api_submit_returns_entities_key`
  - `test_submit_grants_owner_admin_binding`
  - `test_resubmit_of_submitted_record_is_noop`: kept from ADR 0026 §6.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them and confirm they pass:** `... test pipes.config pipes.catalog.tests.test_config_intake ...`
- [ ] **Step 5: Commit.** `feat(config): catalog configs create masters only; remove catalog param (ADR 0029 §4)`

---

## Phase C: Remove old structures

### Task 15: Final migration 0013 and dead-code removal

**Files:**
- Create: `pipes/catalog/migrations/0013_remove_shared_catalog_structures.py`
- Modify: `pipes/catalog/models.py`, `pipes/catalog/signals.py`, `pipes/catalog/admin.py`, `pipes/catalog/helpers/utils.py`
- Test: rewrite the remaining fixture-only users of the old structures on `factories.py`: `test_utils.py`, the non-view classes left in `test_catalog_curator_role.py`, `test_catalog_collaborator_views.py`, `test_catalog_access_group_views.py`, `test_catalog_ungrouped_access_views.py`, `test_catalog_create_view.py`, `test_catalog_comment_views.py`. Delete `test_catalog_curation_chips.py`, since `get_curation_chips` is gone and `catalog_chips` is covered in Task 3. Then run the whole suite.

**Interfaces:**
- Produces:
  - Migration 0013 (dependency 0012):
    - `AlterField catalog` → non-null
    - `AlterField entity` → PROTECT
    - `AlterUniqueTogether (('catalog', 'entity'),)`
    - `RemoveField CatalogItem.entity_version`, `RemoveField Catalog.items`, `RemoveField CatalogGroup.items`
    - `DeleteModel CatalogCurationItem`
  - `signals.py` drops `seed_curation_item_on_catalog_items_add`.
  - `admin.py`: `CatalogItemAdmin.list_display = ['id', 'catalog', 'entity', 'group', 'status', 'approved_public', 'archived', 'created_at']`, `list_filter = ['status', 'archived', 'catalog', 'entity__kind']`, `raw_id_fields = ['entity', 'catalog', 'group', 'created_by']`. The `filter_horizontal = ['items']` is removed from `CatalogAdmin` and `CatalogGroupAdmin`.
  - `helpers/utils.py` deletes `get_visible_catalog_items`, `_get_visible_catalog_items_uncurated_binding_only`, `get_curation_chips` and `get_user_role_on_catalog_item`, after `grep` proves they have no callers. It keeps `get_visible_catalogs`, the `user_can_curate*` functions, the render helpers and `build_catalog_record_info`.

- [ ] **Step 1: Prove nothing reads the old structures.** Run `grep -rnE "CatalogCurationItem|curation_entries|curation_items|entity_version|catalog_groups|\.catalogs\b|catalogs__|get_visible_catalog_items|get_curation_chips|get_user_role_on_catalog_item|catalog\.items|group\.items|\.items\.(add|set|remove|all|filter)" pipes --include='*.py' --include='*.html' --include='*.txt' | grep -v '/migrations/'`. Expected: no catalog-related matches. A hit on non-catalog `entity_version` in `pipes/domain` or `pipes/project` is fine and should be confirmed by reading it. Fix every catalog hit before continuing.
- [ ] **Step 2: Apply the model changes** and generate 0013 with `makemigrations catalog --name remove_shared_catalog_structures`. Review it: it must contain only the operations listed above.
- [ ] **Step 3: Migrate from scratch and run the full suite.** Run `docker compose exec app python manage.py migrate catalog zero --settings pipes.settings.local` (on a throwaway dev DB), then `migrate`, then `test --settings pipes.settings.local`. Expected: the migrations run with no traceback and the full suite passes.
- [ ] **Step 4: Dry run against a copy of the deployed data.** Restore a dump into the dev DB, then run `migrate catalog 0011`, then `python manage.py catalog_migration_report`, then `migrate`. Expected: the report prints, every listed anomaly has been reviewed with the user, `migrate` completes, and pages are spot-checked in a browser: `/catalogs/<pk>/`, a migrated item page with its stepper, `/catalog/models/`, and the anonymous view of a public item via its old URL.
- [ ] **Step 5: Commit.** `feat(catalog): drop CatalogCurationItem and shared M2M structures (ADR 0029 §13)`

### Task 16: Documentation

**Files:**
- Modify: `docs/ADRs/0029-catalog-item-versioning-and-curation-workflow.md` (Status → Accepted, the `**Updated:**` date, the related_name deviation noted in §1), ADRs 0012, 0016, 0019, 0020, 0023, 0024, 0025, 0026, 0028 (per ADR 0029 §14: each superseded section rewritten to describe the current system or replaced with a pointer to 0029, plus its `**Updated:**` line), `docs/claude/04-adrs-table.md` (drop "(Proposed)"), `CLAUDE.md` §2 tree (new views, helpers, management command, removed views), `docs/claude/02-project-modules.md` (the `catalog` and `config` entries), and `cli/README.md` if Task 14 changed the CLI.

- [ ] **Step 1: Check the docs against the code.** For every view, helper and URL name the docs mention, confirm it exists: `grep -rn "<name>" pipes`. Expected: no stale references to `CatalogCurationItem`, `CatalogItemEditView`, `CatalogItemCurateView`, `get_visible_catalog_items`, `require_binding_for_uncurated` or `Catalog.items` outside history-free supersession pointers.
- [ ] **Step 2: Apply the edits.** State facts directly, with no change-history wording (CLAUDE.md §5).
- [ ] **Step 3: Commit.** `docs: ADR 0029 accepted; supersede curation sections in ADRs 0012-0028; update CLAUDE.md`
