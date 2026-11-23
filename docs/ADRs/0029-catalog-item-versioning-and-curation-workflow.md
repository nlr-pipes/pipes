# ADR 0029 — Per-Catalog Item Versioning and a Visible Curation Workflow

**Date:** 2026-11-20
**Updated:** 2026-11-22
**Status:** Accepted. This ADR supersedes the parts of ADRs 0012, 0016, 0019, 0020, 0023, 0024,
0025, 0026 and 0028 listed in §14. Those ADRs describe the current system or point here.

---

## Context

Four problems with the current catalog curation and publication design:

1. **Two overlapping edit pages.** `CatalogItemEditView` (Admin, catalog-agnostic) and
   `CatalogItemCurateView` (Curator, catalog-scoped) both edit the same
   `EntityVersion.metadata` in place, under different permission models. Users can't tell
   which page to use or what each one changes.
2. **Metadata is shared across catalogs.** One `CatalogItem` row is shared by every catalog it
   belongs to (`Catalog.items` M2M), and it points at a single `EntityVersion`. A curator
   correcting metadata in Catalog A silently changes what Catalog B shows. A catalog Admin of
   A can change content B's curators approved. ADR 0012 calls `CatalogItem` an "immutable
   snapshot," but in practice both edit views mutate the shared version in place.
3. **Status is split across models.** Because the item row is shared, per-catalog status has
   to live in a side table (`CatalogCurationItem`). Public approval
   (`CatalogItem.approved_public`) is global, so approving X in one catalog makes it public in
   every catalog.
4. **The workflow is invisible.** Nothing on any page tells a user what stage an item is in,
   who acts next, or what's required to move it forward. The rules are buried in permission
   checks: Admin never implies Curator, scope resolution, the requirement that an item be
   curated before it can be public.

This ADR is scoped entirely to the catalog app (`catalog_model` and `catalog_dataset` kinds).
The project/model/run/dataset/task domain hierarchy and its use of `EntityVersion` are
unchanged.

---

## Decision

### 1. Data model

Four models: `CatalogItem`, `Catalog`, `CatalogGroup`, `CatalogUngroupedScope`. There is no per-catalog curation table and no version table.

```
Entity X ── EntityVersion (master)          one current row, edited in place by X's owners
   │              ┆
   │              ┆ metadata copied on "add to catalog" and on "pull in master changes"
   │              ▼
   ├── CatalogItem (A, X) ──▶ Catalog A     live_metadata · pending_metadata · status · ...
   └── CatalogItem (B, X) ──▶ Catalog B     its own copies, its own status
```

**`Entity` + `EntityVersion` = X's master.** Unchanged models. For catalog kinds, the entity
keeps exactly one `EntityVersion` row (`is_current=True`), edited in place. Saving never
creates a new version row. The master's displayed status is always **Version Initialized**.
This is a label derived from the kind, not a stored field. `Entity.is_active=False` marks a
retired master (§5).

**`CatalogItem` = X as it appears in one catalog.** One row per `(catalog, entity)`.

| Field | Type | Meaning |
|---|---|---|
| `catalog` | FK `Catalog`, CASCADE, `related_name='catalog_items'` | `catalog.catalog_items.all()` lists the catalog's copies. |
| `entity` | FK `Entity`, PROTECT, `related_name='catalog_items'` | `entity.catalog_items` lists every catalog copy of X. PROTECT enforces §5: a master can't be hard-deleted while any catalog holds it. |
| `group` | FK `CatalogGroup`, null, SET_NULL, `related_name='catalog_items'` | At most one group, which must belong to `catalog` (validated in `clean()` and in every write path). Null means ungrouped. `group.catalog_items` lists the group's items. |
| `live_metadata` | JSON, null | The released copy every viewer sees. Null until the first Version Curated. |
| `live_fingerprint` | Char(64), blank | Fingerprint of the master metadata `live_metadata` was copied from. |
| `pending_metadata` | JSON, null | The copy under review. Null when nothing is under review. |
| `pending_fingerprint` | Char(64), blank | Fingerprint of the master metadata `pending_metadata` was copied from. |
| `dismissed_fingerprint` | Char(64), blank | Master fingerprint whose pull-in a curator discarded (§3). |
| `status` | Char, choices | `curation_required` · `in_curation` · `version_curated` (§2). |
| `approved_public` | Bool | Applies to the live copy in this catalog only. |
| `published_by` / `published_at` | FK User / DateTime, null | Stamped when `approved_public` turns True, cleared when it turns False. |
| `archived` | Bool | §5. A flag, independent of `status`. |
| `archived_by` / `archived_at` | FK User / DateTime, null | |
| `created_by` / `created_at` | existing fields | Mean "added to this catalog by/at." |
| `curation_started_by` / `curation_started_at` | FK User / DateTime, null | Last move into In Curation. |
| `curated_by` / `curated_at` | FK User / DateTime, null | Last move to Version Curated. |
| `note` | Text | Append-only history log (§6). |

Constraint: `unique_together = ('catalog', 'entity')`.

`CatalogItem` has no `entity_version` FK. It reaches the master through `entity`.

**Fingerprint.** SHA-256 hex of the master metadata serialized as canonical JSON
(`json.dumps(metadata, sort_keys=True, separators=(',', ':'))`), computed by `metadata_fingerprint` in
`pipes/catalog/helpers/fingerprint.py`.

**Concurrent edits.** Curation forms carry hidden `expected_status`, `pending_fingerprint` and
`pending_content_fingerprint` inputs (`pending_content_fingerprint` is a form field, not a model
field: the fingerprint of the current `pending_metadata`, checked in `CatalogItemActionView`). A
save, start, return, curate, or discard whose values differ from the row is refused with
"This item changed since you opened it. Reload and try again." and nothing is written. Every
lifecycle mutator re-reads the row under `select_for_update`.

### 2. Lifecycle and status

Authoring and catalog review are two separate lifecycles with distinct vocabulary:

```
ConfigRecord:  Draft ─▶ Validated ─▶ Submitted            (unchanged, ADR 0005)
                                        │ creates X's master
                                        ▼
Master:                          Version Initialized
                                        │ catalog Admin adds X to catalog A
                                        ▼
CatalogItem (A, X):   Curation Required ─▶ In Curation ─▶ Version Curated  (+ optional Approved Public)
```

**`status` describes the pending copy when there is one, and otherwise the live copy.**
Invariant: `pending_metadata IS NULL ⇔ status = 'version_curated'`, and
`status = 'version_curated' ⇒ live_metadata IS NOT NULL`.

Allowed moves, all by a Curator at the item's scope (§7):

| Move | Effect |
|---|---|
| Curation Required → In Curation | Stamps `curation_started_by/at`. |
| In Curation → Curation Required | Step back, for example on handoff. |
| In Curation → Version Curated | `pending_metadata` replaces `live_metadata`. `pending_fingerprint` replaces `live_fingerprint`. Pending is cleared and `curated_by/at` is stamped. If the item is `approved_public`, the same POST must re-agree to the Publication Disclaimer to keep it public. Otherwise `approved_public` is cleared, and the new version is released to logged-in viewers only. |
| Version Curated → In Curation ("Withdraw curation") | The live copy is withdrawn and `approved_public` is cleared. With no pending copy, the live copy moves into pending (status In Curation), and `curation_started_by/at` record the withdrawing curator. With a pending copy, the live copy is dropped and the pending copy keeps its own status. Either way the item has no live version until it's curated again. |

Curation Required → Version Curated is not allowed. Review always passes through In Curation.

**Approved Public** is a flag, not a status. A Curator can set it only when
`status = 'version_curated'`, in the same POST that agrees to the Publication Disclaimer, as
today (ADR 0023). A successful approval sends the existing confirmation email.

There is no Rejected or Changes Requested state. A version that won't be approved stays where
it is, its pending changes are discarded (§3), or a catalog Admin removes the item (§5).

### 3. Copies, master changes and pull-in

- **Add to catalog** (catalog Admin, §7): creates `CatalogItem(catalog, entity)` with
  `pending_metadata` = a copy of the master's current metadata, its fingerprint, and status
  Curation Required.
- **Master edits** never change any catalog copy.
- **"Master changed" notice** on the catalog item page and in the Manage page overview. It
  shows when the master's current fingerprint differs from the fingerprint of the copy under
  review (`pending_fingerprint` if pending exists, else `live_fingerprint`) **and** from
  `dismissed_fingerprint`. The notice offers a field-by-field diff between the master and that
  copy. The notice is hidden for a retired master.
- **Pull in** (Curator): replaces `pending_metadata` (creating it if absent) with a fresh copy of
  the master, sets status Curation Required, and clears `dismissed_fingerprint`. If a pending
  copy exists, the confirm dialog warns that curator edits made to it will be lost and shows
  the diff of what will be replaced. The live copy keeps serving viewers throughout.
- **Discard pending changes** (Curator): offered only when a live copy exists. It clears the
  pending copy, sets status Version Curated, and records the discarded copy's source
  fingerprint in `dismissed_fingerprint`, so the notice stays hidden until the master changes
  again. A note is required. When no live copy exists, discard isn't offered, and removal goes
  through §5 instead.

### 4. Who edits what

- **Master metadata**: edited in place on the master page by users with an `Entity` binding on X
  at Editor (level 3) or higher (`UserResourceBinding` or `GroupResourceBinding`, the latter
  directly or through a group). Catalog roles grant nothing on the master.
- **Pending copy**: edited in place on the catalog item page by a Curator at the item's scope,
  in the same form and POST as the status change. The live copy is never edited directly.
  It changes only through Version Curated.
- Both forms use the existing schema-driven form (`build_metadata_form_fields` /
  `apply_metadata_form_submission`) and the same `BaseValidator` +
  `validate_required_non_empty_fields` validation.
- **Configs only create masters.** Config submission never updates an existing master and never
  attaches items to a catalog. The web `catalog` param does not exist, and `ConfigSubmitAPI` rejects a
  `catalog` field with an error (`catalog_param_removed`). `_ingest_catalog_items()` creates `Entity` + `EntityVersion` +
  Admin `UserResourceBinding` only, with no `CatalogItem`. The ConfigRecord ↔ Entity group
  binding mirror (ADR 0012 §7a) applies to the master.

### 5. Removing X from a catalog, and retiring a master

**Remove from catalog** (catalog Admin):
- When the item has never had a live version (Curation Required or In Curation, with
  `live_metadata` null), a simple confirm deletes the `CatalogItem`.
- Every lifecycle transition except restore is refused on an archived item.
- Otherwise a dialog states what's at stake (who curated it and when, who approved it for
  public and when) and offers:
  - **Archive** (the default): sets `archived`. The item is hidden from every list, Browse,
    search, the API, public pages, Examples and the assistant, and it's excluded from the
    overview counts. Everything on the row is kept. It's listed in an Archived section on the
    Manage page, visible to the catalog's Admins and Curators. **Restore** (catalog Admin)
    clears `archived` and brings back the exact prior state, including `approved_public`.
  - **Delete permanently**: requires typing X's name. The `CatalogItem` row is deleted, and
    adding X again starts over at Curation Required.
  - A pointer to **Ask a curator to clear Approved Public** (clearing it is Curator-only) for
    the case where the goal is only to hide X from anonymous visitors.

**Add to catalog** is refused for a retired master with an error message and a redirect (the
batch rolls back).

**Delete master** (X's owner, Admin level on the Entity, as today):
- If any `CatalogItem` references X, including archived ones, the master is **retired**
  (`Entity.is_active=False`). It disappears from owners' lists, can't be edited, and can't be
  pulled from. Every catalog copy stays, with a "Master retired" badge. Each catalog's Admins
  decide whether to archive or delete their copy. The confirm dialog says Delete retires
  whenever any copy exists, including copies the viewer can't see.
- If no `CatalogItem` references X, the master is hard-deleted, as today.
- A retired master shows no Delete button. A Delete POST on a retired master writes nothing and
  answers "This master is already retired."

Deleting a whole `Catalog` cascades to its `CatalogItem` rows. Masters are unaffected.

### 6. History (`CatalogItem.note`)

`note` is an append-only plain-text log, one line per action, newest last in storage and shown
newest first:

```
2026-11-20 14:03 · Cara Lin · In Curation → Version Curated · "Checked units and links"
```

Lines are appended by the server, never typed in full by a user, for: added to catalog, status
moves, pull-in, discard (note required), archive, restore, Approved Public set or cleared, and
master retired. The user's optional comment goes at the end of the line. The UI shows `note`
read-only in a History box under the stepper and offers no way to edit it. The stepper reads
its who/when values from the dedicated fields in §1, never by parsing `note`.

`note` names curators and holds their comments, so it is shown only to a viewer who passes
`can_see_pending` for the item (a Curator at the item's scope, a catalog Admin, or a
superuser). Everyone else, including a plain bound Viewer and a logged-in viewer of a public
catalog, sees no History box, and the API returns `note: null` to them (§11). The stepper is
shown to every viewer of the item page.

### 7. Permissions

| Action | Who |
|---|---|
| Edit master metadata | `Entity` binding on X, Editor (level 3) or higher |
| See master content | Any `Entity` binding on X |
| Add X to a catalog | Catalog Admin (level 5 on the `Catalog`). The picker lists only masters the Admin can see (an `Entity` binding on X). |
| Archive / restore / delete-from-catalog | Catalog Admin |
| Edit pending copy, change status, set or clear Approved Public, pull in, discard | Curator at the item's scope: catalog-wide, the item's `group`, or `CatalogUngroupedScope` when `group` is null. Plain role+binding check (ADR 0021). Never satisfied by Admin alone, and never by `Entity` bindings. |
| See pending content | The item's Curators (as above), catalog Admins, superusers |
| Retire / delete master | Admin on X's `Entity`, as today |

Because each item has at most one group, "who curates this item?" always has exactly one
answer: catalog-wide Curators plus that one scope's Curators.

### 8. Visibility

Live is what anyone outside the review sees. A `CatalogItem` row is visible:

| Viewer | Sees |
|---|---|
| Anonymous | Items in a catalog with `Catalog.is_public=True`, with `live_metadata` set, `approved_public=True`, not archived. Live copy only. |
| Logged in, can see the catalog (`get_visible_catalogs`) | Items with a live copy, not archived. Live copy only. |
| RBAC-bound to the catalog, a group, or the ungrouped scope (not a Curator there) | The above, plus in-progress items (no live copy) as **status only**: name, stage, stepper. No metadata. |
| The item's Curators, catalog Admins, superusers | Everything, including pending content. Archived items appear only in the Manage page's Archived section. |

A group-scoped curator sees other sections' in-progress items on Browse as status-only (no
metadata). The Manage page is a per-section workspace: a scoped curator sees only their own
sections there, including Archived. For a viewer who isn't bound to the entity and can see
several copies, list search and filters match the first visible copy by catalog name.

Masters: content only for `Entity`-bound users (§7). For anyone else, X's master page shows only
X's name and the list of catalog copies they can see, each linking to that copy.

`pipes/catalog/helpers/visibility.py` implements these rules: `live_items`,
`status_visible_items`, `archived_items`, `visible_masters`, `catalog_chips`,
`user_can_see_master`, `user_can_edit_master`, `user_can_curate_item`, `can_see_pending`.
Visibility is expressed as explicit live/pending/archived conditions on `CatalogItem`.

### 9. Pages and URLs

**Master page**: `/catalog/models/master/<entity_pk>/` and
`/catalog/datasets/master/<entity_pk>/`.
- Metadata (`Entity`-bound users), with an **Edit** button for Editor+ (an edit page at
  `.../master/<entity_pk>/edit/`).
- An **In catalogs** list: one row per catalog copy the viewer can see, with that catalog's
  status chip, Approved Public, and an "Archived" or "Master retired" badge where it applies.
- The item-level Collaborators panel (ADR 0012 §6, binding target `Entity`) is on this page.

**Catalog item page**: `/catalog/models/<pk>/` and `/catalog/datasets/<pk>/`, where `<pk>` is
the `CatalogItem` id. A migrated row keeps the pk of the shared item it came from in its first
catalog (§13), so an item URL resolves to that catalog's copy.
- **Status stepper**: Version Initialized → Curation Required → In Curation → Version Curated →
  Approved Public (marked optional). Each completed step shows who did it and when, and the
  current step is highlighted.
- **What's next**, based on the viewer's role:
  - Curator: the action to take and what's required.
  - Admin who isn't a Curator: "Waiting on Curators: [names] ([scope])," with a hint about
    granting Curator.
  - X's owner: "With the catalog's Curators. Master edits appear here only when a Curator pulls
    them in."
  - Plain viewer: no guidance box.
- Blocked actions are rendered disabled with their reason (for example, "Approve Public:
  requires Version Curated"), never hidden.
- **Live** and **Pending** shown side by side when both exist, plus the "master changed"
  notice with View diff and Pull in.
- For Curators: one form for editing the pending copy and changing status, plus Discard
  pending changes and Withdraw curation. For catalog Admins: Archive / Remove.
- **History** box (§6), shown only to viewers who pass `can_see_pending`.

**URL names**: item page `mycatalog_model_detail` / `mycatalog_dataset_detail`
(`CatalogItemDetailView`); master page `mycatalog_model_master` / `_edit` / `_delete` and the
`mycatalog_dataset_*` equivalents (`CatalogMasterDetailView`, `CatalogMasterEditView`,
`CatalogMasterDeleteView`); lifecycle POSTs at `catalog_item_action`
(`CatalogItemActionView`), `catalog_item_add`, `catalog_item_remove`, `catalog_item_restore`.

**Redirects**: `/catalog/models/<pk>/edit/`, `/catalog/datasets/<pk>/edit/` and
`/catalogs/<catalog_pk>/items/<pk>/curate/` are served by `CatalogLegacyRedirectView`. The
`edit` routes redirect to the catalog item page. The `curate` route resolves to that catalog's
copy of the same entity, even when the shared pk moved to another catalog.

**Manage page** (`/catalogs/<pk>/`, `CatalogDetailView`): a **curation overview** at the top
with counts for Curation Required, In Curation, Version Curated (of which Approved Public),
and Archived, plus a "N items have master changes waiting" line.
- Each count is a filter for the section grids below.
- Counts respect §8 for the viewer.
- A section filter is included.
- A collapsible "How curation works here" legend explains the stages and who can do what.
  Its collapsed state is remembered per browser.
- Item cards show their stage badge plus "pending update" and "master changed" markers.
- Admins get a per-card "Move to…" control that reassigns the item's group (or Ungrouped)
  without losing curation state.
- The add-item picker lists masters per §7.

**Models / Datasets lists** (`/catalog/models/`, `/catalog/datasets/`):
- **Logged in**: one row per master the user can see (`Entity`-bound, or with at least one
  catalog copy visible to them). Each row has status chips per visible catalog. The name links
  to the master page, or straight to the catalog copy when the user isn't `Entity`-bound and
  exactly one copy is visible. Configs in Flight is unchanged.
- **Anonymous**: one row per (public catalog, X) whose live copy is Approved Public, showing
  the catalog name and linking to the catalog item page.

**Deferred**: a cross-catalog "My Curation Work" page.

### 10. Other read-only surfaces

Catalog Browse, the `/catalog/` landing page, the Examples browser (ADR 0028), the assistant's
`search_catalog` tool and every `?q=` search read **`live_metadata` only** and apply §8.
Status-only rows (no live copy) appear only where §8 allows, and never contribute metadata to
search, Examples or the assistant.

### 11. REST API (ADR 0019)

The same five read-only URLs. Each item in a response is one `CatalogItem` (a catalog copy):
- New `catalog` field.
- `metadata` is always the live copy, or `null` for a status-only row.
- `status` is `curation_required | in_curation | version_curated`.
- New `approved_public` and `has_pending_update` fields.
- `note` (history, which includes curator names and comments) is returned only to a caller who
  passes `can_see_pending` for that item (§6); it is `null` for everyone else, including
  anonymous callers, plain bound Viewers and logged-in viewers of a public catalog.
- Item detail returns 404 for an item the caller can't see.
- `?status=` takes the new values.

Pending content and masters are never returned. This is a breaking change with no
compatibility layer, since the API has no external consumers.

### 12. Curator notification email (ADR 0024)

The per-section, manual, admin-triggered button (ADR 0024) is unchanged. Qualifying items: those with a pending
copy (Curation Required or In Curation), and those with an active "master changed" notice.
"Version Curated but not Approved Public" does not qualify. There is no `require_public_approval`
parameter. There are no automatic emails.

### 13. Data migration

The catalog tables are deployed with real data, so the migration preserves it and
`python manage.py migrate` runs without errors. Three migrations in the `catalog` app:

1. **0011 `catalogitem_per_catalog_fields` (schema add).** Adds every new `CatalogItem` field
   from §1 as nullable/blank, plus a temporary nullable `catalog` FK. No constraint yet.
2. **0012 `split_shared_catalog_items` (data, `RunPython`).** Implemented by
   `migrate_shared_items` in `pipes/catalog/helpers/legacy_migration.py`. It is idempotent: a
   row that already has a catalog keeps only that catalog and is not split again. For each
   existing `CatalogItem`, ordered by pk:
   - Find its catalogs (`Catalog.items`, ordered by pk).
   - **No catalog**: delete the `CatalogItem` row. The `Entity` and `EntityVersion` are kept,
     and X becomes a master at Version Initialized.
   - **First catalog**: reuse this row (keeping its pk, so URLs stay valid). **Each further
     catalog**: create a new row for the same entity.
   - Per row, map that catalog's `CatalogCurationItem` (no row is treated as `uncurated`):

     | Old status | New `status` | Metadata copy (`EntityVersion.metadata`) goes to |
     |---|---|---|
     | `uncurated` | `curation_required` | `pending_metadata` |
     | `in_curation` | `in_curation` | `pending_metadata` |
     | `curated` | `version_curated` | `live_metadata` |

     The matching `*_fingerprint` is set to the fingerprint of that metadata.
   - `approved_public` / `published_by` / `published_at`: copied onto every row of that item
     whose new status is `version_curated`, and cleared on the others.
   - `curated_by` / `curated_at` are copied from `CatalogCurationItem`. `created_by` /
     `created_at` (added by/at) are copied from the original item.
   - `note` = original `CatalogItem.note` + `CatalogCurationItem.note` (where non-empty) + one
     line `"<date> · system · Migrated from shared catalog item #<old pk>"`.
   - `group` = the first of the item's `CatalogGroup`s within that catalog by
     `(order, name)`, or null.
   - **Duplicate (catalog, entity) pairs** (two old items for the same entity in the same
     catalog): keep the most recently created item's row for that catalog. The others lose
     their link to that catalog, and their `note` content is appended to the kept row.
3. **0013 `remove_shared_catalog_structures` (schema finalize).** Starts with a guard
   (`RunPython`) for `CatalogItem` rows still lacking a catalog (only possible if pre-0029 code
   wrote one after 0012 ran, in a mixed deploy). A catalog-NULL row with no `Catalog.items` link
   is deleted, applying 0012's orphan rule (the row goes, the master `Entity` stays). If any
   catalog-NULL row still has a `Catalog.items` link, the migration raises and deletes nothing,
   with the message "catalog 0013: N catalog items still have catalog links but no catalog;
   restore the pre-deploy snapshot and rerun migrations from a single runner". Then it removes `Catalog.items` and `CatalogGroup.items`, adds
   `unique_together ('catalog', 'entity')`, makes `catalog` non-null with
   `related_name='catalog_items'`, changes `entity` to PROTECT, deletes `CatalogCurationItem`
   (any rows still present are mapped already by 0012, or stale because their item had left that
   catalog), and removes `CatalogItem.entity_version`.

**Dry run.** `manage.py catalog_migration_report` runs 0012's mapping at migration state 0011
against historical models, inside a transaction that is always rolled back, and prints a report.
It refuses to run unless the `catalog` app is at exactly 0011. The report lists: item counts
before and after, rows per catalog, status counts before and after, items dropped as
no-catalog (with those carrying a note), items in several groups, duplicate pairs with each
copy's old status and public flag, the groups duplicate losers lose, Approved Public items with
no curated catalog, groups from another catalog, and stale curation rows (their item left that
catalog; 0013 deletes them). Run it in the docker `app` container against a copy of the deployed
database before deploy.

**Single runner.** Migrations run from one runner, never concurrently from several containers.

**Reverse.** 0012's reverse function (`reverse_shared_items`) rebuilds `Catalog.items`,
`CatalogGroup.items` and `CatalogCurationItem` from the per-catalog rows, as a best effort.
Archive state, pending copies distinct from live, and history lines can't be represented in the
old schema. **A database snapshot taken immediately before deploy is the supported rollback.**

### 14. ADRs superseded on implementation

| ADR | Sections |
|---|---|
| 0012 | §1 (`CatalogItem`, `Catalog.items`, `CatalogGroup.items` M2M), §5 (`catalog` param at ingestion), §7 (visibility), §11–12 (list/detail pages), §20 (curation lifecycle, edit page) |
| 0016 | Status values and the metadata edit page |
| 0019 | Item serializer fields and `?status=` values |
| 0020 | §3 (`CatalogCurationItem`), §4 (visibility), §5 (`CatalogItemEditView` / `CatalogItemCurateView`) |
| 0023 | `approved_public` is global → per-catalog-item, and applies to the live copy |
| 0024 | Qualifying items |
| 0025 | Anonymous rule restated in terms of live copy + `approved_public` |
| 0026 | Inventory visibility (`require_binding_for_uncurated`) and the Models/Datasets list content |
| 0028 | Examples are sourced from `live_metadata` |

---

## Consequences

- One metadata-editing surface per object. Owners edit the master, and Curators edit a
  catalog's pending copy. There is no Edit/Curate duplication.
- Catalogs can't affect each other. Curating, approving for public or archiving in Catalog A
  never changes Catalog B.
- Every stage, actor and next step is shown on the page (stepper, What's next, overview,
  History) instead of being implied by permission code.
- A catalog item stores up to two full metadata copies, plus the master. Storage grows
  roughly by the number of catalog memberships, which is acceptable at catalog scale.
- Owners must share an item with a catalog Admin (or their group) before the Admin can add
  it. That's an intentional consent step, coordinated outside the app.
- Master edits reach catalogs only by explicit pull-in. Curators see a notice with a diff and
  decide.
- Older released versions aren't kept. Only the current live copy and at most one pending copy
  exist. A version table can be added later if release history becomes a requirement.
- Breaking changes: API `status` values and one row per catalog copy, rejection of the
  `ConfigSubmitAPI` `catalog` field. The `edit` and `curate` URLs serve redirects only
  (`CatalogLegacyRedirectView`, §9); neither renders an edit page.
