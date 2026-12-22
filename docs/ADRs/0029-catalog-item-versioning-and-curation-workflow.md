# ADR 0029 — Per-Catalog Item Versioning and a Visible Curation Workflow

**Date:** 2026-11-20
**Updated:** 2026-11-22, 2026-11-23 (×11), 2026-11-24 (×7), 2026-12-01 (×2), 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-09, 2026-12-10, 2026-12-14, 2026-12-21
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
creates a new version row. The master carries no curation status, and its page shows
none. **Version Initialized** is the first step of each catalog copy's Curation progress,
recording when and from which config the master was created. It is a label, not a stored
field. `Entity.is_active=False` marks a retired master (§5).

**`CatalogItem` = X as it appears in one catalog.** One row per `(catalog, entity)`.

| Field | Type | Meaning |
|---|---|---|
| `catalog` | FK `Catalog`, CASCADE, `related_name='catalog_items'` | `catalog.catalog_items.all()` lists the catalog's copies. |
| `entity` | FK `Entity`, PROTECT, `related_name='catalog_items'` | `entity.catalog_items` lists every catalog copy of X. PROTECT enforces §5: a master can't be hard-deleted while any catalog holds it. |
| `group` | FK `CatalogGroup`, null, SET_NULL, `related_name='catalog_items'` | At most one group, which must belong to `catalog` (validated in `clean()` and in every write path). Null means ungrouped. `group.catalog_items` lists the group's items. |
| `live_metadata` | JSON, null | The released copy every viewer sees. Null until the first Published. |
| `live_fingerprint` | Char(64), blank | Fingerprint of the master metadata `live_metadata` was copied from. |
| `pending_metadata` | JSON, null | The copy under review. Null when nothing is under review. |
| `pending_fingerprint` | Char(64), blank | Fingerprint of the master metadata `pending_metadata` was copied from. |
| `dismissed_fingerprint` | Char(64), blank | Master fingerprint whose pull-in a curator discarded (§3). |
| `status` | Char, choices | `uncurated` · `in_curation` · `published` (§2), defined by the module-level `CatalogItemStatus` (`models.TextChoices`). The field takes the `CatalogItemStatus.get_choices` callable, so the migration stores a reference, not the list, and editing a status needs no migration; a database that holds other stored strings is converted with `scripts/sql/catalog_item_status_rename.sql`. |
| `approved_public` | Bool | Applies to the live copy in this catalog only. |
| `published_by` / `published_at` | FK User / DateTime, null | Stamped when `approved_public` turns True, cleared when it turns False. |
| `version_name` | Char(100), blank | A curator-set name for this catalog's version of the item, e.g. "2026.1". Set through `lifecycle.set_version_name`, which records it in the history. Publishing (`curate`) needs one: while the item has none, the Published step shows a required input prefilled with `<catalog-slug>-<YYYY-MM-DD>`, the action refuses a blank name, and `lifecycle.curate(version_name=)` stores the given name (an existing name is kept). |
| `logo` / `pending_logo` | Image, null | The live and pending copies' stored logo images, kept in the `catalog_logos` storage (ADR 0040). `live_logo` returns `logo` only while a live copy exists. |
| `archived` | Bool | §5. A flag, independent of `status`. |
| `archived_by` / `archived_at` | FK User / DateTime, null | |
| `created_by` / `created_at` | existing fields | Mean "added to this catalog by/at." |
| `updated_at` | DateTime, `auto_now` | When this catalog copy last changed. Every lifecycle transition saves the full row, so it moves with each status, metadata, public-approval, archive or version-name change. Migration 0003 adds it and fills existing rows with their `created_at`. |
| `curation_started_by` / `curation_started_at` | FK User / DateTime, null | Last move into In Curation. |
| `curated_by` / `curated_at` | FK User / DateTime, null | Last move to Published. |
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
CatalogItem (A, X):   Uncurated ─▶ In Curation ─▶ Published  (+ optional Approved Public)
```

**`status` describes the pending copy when there is one, and otherwise the live copy.**
Invariant: `pending_metadata IS NULL ⇔ status = 'published'`, and
`status = 'published' ⇒ live_metadata IS NOT NULL`.

Pages never show `status` on its own. Two derived properties split it for display:
`CatalogItem.display_status` is the status of the version viewers see (Published
whenever a live copy exists, else `status`), and `CatalogItem.pending_update_status` is the
status of an update under review on top of a live copy (`status` when both copies exist, else
`None`). Approved Public applies to the live copy, so it always sits next to `display_status`.
An item with a curated, public version and a pending update at Uncurated reads
"Published · Approved Public" to viewers, and "Published · Pending update ·
Uncurated · Approved Public" on the Manage page and the item page.

Allowed moves, all by a Curator at the item's scope (§7):

| Move | Effect |
|---|---|
| Uncurated → In Curation | Stamps `curation_started_by/at`. |
| In Curation → Uncurated | Step back, for example on handoff. |
| In Curation → Published | `pending_metadata` replaces `live_metadata`. `pending_fingerprint` replaces `live_fingerprint`. Pending is cleared and `curated_by/at` is stamped. If the item is `approved_public`, the same POST must re-agree to the Publication Disclaimers to keep it public. Otherwise `approved_public` is cleared, and the new version is released to logged-in viewers only. |
| Published → Uncurated ("Withdraw curation") | The live copy is withdrawn and `approved_public` is cleared. With no pending copy, the live copy moves into pending at Uncurated, and `curation_started_by/at` are cleared, so a Curator starts curation again before anyone edits it. With a pending copy, the live copy is dropped and the pending copy keeps its own status. Either way the item has no live version until it's curated again. |

Uncurated → Published is not allowed. Review always passes through In Curation.

**Approved Public** is a flag, not a status. A Curator can set it only when
`status = 'published'`, in the same POST that agrees to the Publication Disclaimers, as
today (ADR 0023). A successful approval sends the existing confirmation email.

There is no Rejected or Changes Requested state. A version that won't be approved stays where
it is, its pending changes are discarded (§3), or a catalog Admin removes the item (§5).

### 3. Copies, master changes and pull-in

- **Add to catalog** (catalog Admin, §7): creates `CatalogItem(catalog, entity)` with
  `pending_metadata` = a copy of the master's current metadata, its fingerprint, and status
  Uncurated. ADR 0039 adds a second, self-service entry point to the same
  `add_to_catalog` call, gated on the master's own Editor+ access rather than catalog-Admin
  status.
- **Logos** (ADR 0040) move with the metadata. Add to catalog and pull in take the master's logo
  into `pending_logo` (its stored image when current, else a download of `logo_url`; the view reads
  or downloads before the row lock; a failure leaves
  `pending_logo` empty and is written to the history), a curation save re-downloads only when the
  pending `logo_url` changed, curate moves `pending_logo` to `logo`, withdraw moves it back and
  discard deletes it. `reload_logo` is a `CatalogItemActionView` action; setting or removing the
  logo directly is `CatalogItemLogoView` (`catalog_item_logo`), at any status; the master's own logo
  is set from the master page by `CatalogMasterLogoView` and changes no copy.
- **Master edits** never change any catalog copy.
- **"Master changed" notice** on the catalog item page and in the Manage page overview. It
  shows when the master's current fingerprint differs from the fingerprint of the copy under
  review (`pending_fingerprint` if pending exists, else `live_fingerprint`) **and** from
  `dismissed_fingerprint`. The notice offers a field-by-field diff between the master and that
  copy. The notice is hidden for a retired master.
- **Pull in** (Curator): replaces `pending_metadata` (creating it if absent) with a fresh copy of
  the master, sets status Uncurated, and clears `dismissed_fingerprint`. The Pull in
  master button opens a confirm modal (`#pull-in-modal`) that states the item goes to
  Uncurated and, when a live copy exists, that it keeps serving viewers until a new
  version is curated. If a pending copy exists, the modal warns that curator edits made to it
  will be lost; the notice's View diff shows what will be replaced. The live copy keeps
  serving viewers throughout.
- **Discard pending changes** (Curator): offered only when a live copy exists. It clears the
  pending copy, sets status Published, and records the discarded copy's source
  fingerprint in `dismissed_fingerprint`, so the notice stays hidden until the master changes
  again. A note is required: an empty note is flagged under the field, and a filled one opens a
  confirm modal (`#discard-pending-modal`) that warns the pending version and its edits are
  lost. When no live copy exists, discard isn't offered, and removal goes through §5 instead.

### 4. Who edits what

- **Master metadata**: edited in place on the master page by users with an `Entity` binding on X
  at Editor (level 3) or higher (`UserResourceBinding` or `GroupResourceBinding`, the latter
  directly or through a group). Catalog roles grant nothing on the master.
- **Pending copy**: edited in place on the catalog item page by a Curator at the item's scope,
  only while the item is In Curation. Before that it is read only, and Start curation never
  reads form fields. Save changes, Publish Curated Version and Back to Uncurated apply the
  form's edits in the same POST. `lifecycle.update_pending_metadata` and the action endpoint
  both refuse an edit in any other status ("Start curation before you edit the pending
  version."). The live copy is never edited directly. It changes only through Published.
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
- When the item has never had a live version (Uncurated or In Curation, with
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
    adding X again starts over at Uncurated.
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
2026-11-20 14:03 · Cara Lin · In Curation → Published · "Checked units and links"
```

Lines are appended by the server, never typed in full by a user, for: added to catalog, status
moves, pull-in, discard (note required), archive, restore, Approved Public set or cleared, and
master retired. The user's optional comment goes at the end of the line. The UI shows `note`
read-only in the History tab of the item page's Curation card and offers no way to edit it. The stepper reads
its who/when values from the dedicated fields in §1, never by parsing `note`.

`note` names curators and holds their comments, so it is shown only to a viewer who passes
`can_see_pending` for the item (a Curator at the item's scope, a catalog Admin, or a
superuser). Everyone else, including a plain bound Viewer and a logged-in viewer of a public
catalog, sees no History tab, and the API returns `note: null` to them (§11). The stepper is
shown to every viewer of the item page.

### 7. Permissions

| Action | Who |
|---|---|
| Edit master metadata | `Entity` binding on X, Editor (level 3) or higher |
| See master content | Any `Entity` binding on X |
| Add X to a catalog | Catalog Admin (level 5 on the `Catalog`). The picker lists only masters the Admin can see (an `Entity` binding on X). The picker is a right-hand side panel that shows each master's contacts and offers one-step "Add selected items", whose notification of the contacts follows ADR 0043 and ADR 0044 (a superuser can choose who is emailed). ADR 0039 adds a second route for X's own Editor+ owner, independent of this row. |
| Archive / restore / delete-from-catalog | Catalog Admin |
| Edit pending copy, change status, set or clear Approved Public, pull in, discard | Curator or Admin at the item's scope: the catalog (every item), the item's `group`, or `CatalogUngroupedScope` when `group` is null. Matched by role name (`utils.CURATION_ROLE_NAMES`), so Editor and below never curate, and never by `Entity` bindings. A `CatalogGroup` Admin curates only that group's items and has no catalog-level Admin rights. |
| Move an item into a different group, or to ungrouped | Curator or Admin at the item's *current* scope — the same check as the row above (`lifecycle.set_group`, `CatalogItemMoveGroupView`), evaluated against where the item is now, not the destination group. Touches only `CatalogItem.group`; it never changes `status`, `approved_public` or any metadata, so a move never resets curation or publication progress. Refused on an archived item, like every transition but restore. Independent of `CatalogUpdateView`'s own bulk `group_<gid>_items`/`ungrouped_items` reassignment (§9), which stays Admin-only and untouched. |
| See pending content | Everyone who can curate the item (as above), catalog Admins, superusers |
| Retire / delete master | Admin on X's `Entity`, as today |

Because each item has at most one group, "who curates this item?" always has exactly one
answer: catalog-wide Curators and Admins, plus that one scope's Curators and Admins.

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

**Logos** (ADR 0040): the item page header shows the item's logo, else its group's logo, else the
default icon; listings show the item's logo else the default icon; the anonymous item header shows
a logo only when present. Catalog and group logos appear in the list, Manage and Browse headers and
are set on the Manage page through `catalog_logo` (`POST /catalogs/<pk>/logo/`, catalog Admin).
Master pages show `logo_url` as text only.

Every confirmation on the catalog pages is a centered Bootstrap modal
(`modal-dialog-centered`): a question, a short list of consequences, Cancel and the action
button, which submits the form. No catalog page asks through the browser's `confirm()`, and
form errors show inline under the field rather than in an `alert()`.

**Master page**: `/catalog/models/master/<entity_pk>/` and
`/catalog/datasets/master/<entity_pk>/`.
- The header shows the title, the master's version number ("Master version v<N>", from the
  current `EntityVersion.version`, plus the metadata's own `version` value when it has one)
  and when it was last updated. On the right sit **Go back** and an **Actions** menu with Edit
  master version (Editor+, edit page at `.../master/<entity_pk>/edit/`) and Retire master or
  Delete master (Admin on the `Entity`).
- `Entity`-bound users see the Versions table, then a **Metadata** title with Team, Authors
  & Contacts directly under it, then the description and the master's metadata table. Empty
  fields are left out of the page; the edit page lists every schema field, empty or not.
- A **Versions** table (`#master-versions`). The first row is always the master itself:
  Version name is the master metadata's `version` value, or "Master version" when that is empty
  or the viewer can't see the master's content (never `EntityVersion.version` or a schema version),
  In catalogs "—", and Last updated from `EntityVersion.updated_at`. Below it sits one row per
  catalog copy the viewer can see, most recently updated first, with three columns. **Version name** is the copy's
  `version_name` ("Unnamed" when blank). **In catalogs** links to the copy and carries that
  catalog's status chip, Approved Public, Archived and Update pending badges. **Last updated**
  is the copy's `updated_at`. Viewers who are not bound to the `Entity` see only this table.
- The item-level Collaborators panel (ADR 0012 §6, binding target `Entity`) is on this page.

**Catalog item page**: `/catalog/models/<pk>/` and `/catalog/datasets/<pk>/`, where `<pk>` is
the `CatalogItem` id. A migrated row keeps the pk of the shared item it came from in its first
catalog (§13), so an item URL resolves to that catalog's copy.
The header shows the title, then, in a row on the same column grid as the content below (so it
spans exactly the left column), the item's description (the curated version's, or the pending
version's when nothing is curated yet) and one borderless **item summary** line
(`partials/catalog-item-meta-strip.html`, a `<dl>` of labelled facts with no boxes or grid):
in this order: Version, Catalog with its section, Status (`display_status`, then "Pending
update · <status>" when `pending_update_status` is set, then Archived / Master retired badges), and Public ("Not approved", or "Approved Public by <name> on <date>"). A viewer who can
curate edits the version name inline (`set_version_name` action). The logged-in page has no
separate publication-status strip. On the right sit **Go back** and an **Actions** menu
with View master version (for `Entity`-bound viewers), and Remove from catalog or Restore to
catalog (catalog Admins). The main column holds the item's metadata under a **Metadata**
heading, with Team, Authors & Contacts directly under the heading and above the metadata
tables or form. When both copies exist (and the viewer passes `can_see_pending`), they sit
in full-width tabs (`partials/catalog-item-version-tabs.html`): **Curated version** ("What
viewers see."), **Pending version** ("Under review, not visible to viewers.") and **Changes
(N)**. Changes is a Field / Curated / Pending table of every leaf field that differs
(`helpers/metadata_diff.py:metadata_changes`, nested sections walked down to the changed
field, e.g. "Requirements › Environment › Packages", in the schema's declaration order). The
page opens on Pending while the curator has the edit form (In Curation) or when nothing
differs, and on Changes otherwise. The pending form stays in the page on every tab, so the
Curation card's buttons that submit it keep working. The **Metadata** title is a header bar with the same background, border, padding and type as
the right column's card headers, so it lines up with "Your access" on the same row; a wide
gap separates it from the header above. When only the pending copy exists, its label joins
that bar as "Metadata – Pending version (under review, not visible to viewers)" with no second
heading above the form.
The whole page is flat: every card has a light 1px border and no shadow. Corners are square,
as on every page (the site-wide rule in `pipes/home/static/css/base.css`; status pills, radio
buttons and the round step markers stay round). The name and description are in the page header and aren't repeated above the curated
metadata; the pending version shows its own name and description only when a curated version
also exists. The
right column holds, top to bottom, Your access, the Curation card (Progress and History tabs)
and the Approved Public card.
- **Curation progress** (`partials/curation-stepper.html`): one block per step, top to bottom:
  Version Initialized, Uncurated, In Curation, Published. Each block shows the
  step's status (Done / Current / Not started), a sentence on what the step means (for
  example "Master version created from config <name>", "Added to catalog <name> and waiting
  for a Curator"), and, once reached, who did it and when (Created / Added / Started /
  Curated by and at, with "—" when the record has no value).
- For a Curator, each step carries the action that moves the item into it: **Start
  curation** in the In Curation step (its own small form, since the pending version is read
  only until then, with a "Read only until curation starts" note above it), and **Mark
  Published** and **Back to Uncurated** in the Published step. Before
  curation starts, Publish Curated Version is shown disabled with "Available after curation
  starts". The In Curation buttons submit the pending form through the HTML `form` attribute,
  so they also save edits made there. The pending form ends with the optional note for the
  history and a **Save changes** button, which keeps edits without changing the status.
- The Published step also carries **Withdraw curation** once a curated version exists,
  folded behind a collapsed "Withdraw curation" line (a native `<details>`) that opens to the
  explanation and the red button, which in turn opens a confirm modal. It
  takes the released version back from viewers, clears Approved Public, and returns the item
  to Uncurated.
- Each done step shows who and when as "Created by / Created at", "Added by / Added at",
  "Started by / Started at" or "Curated by / Curated at". Discard pending changes stays beside the pending version in the main column,
  with its required note.
- **Approved Public** (`partials/curation-public-approval.html`) is its own card after the
  Curation card, with a purple header. It shows Approved or Not approved and, once approved,
  Approved by and Approved at. A Curator gets the Publication Disclaimers checkbox and a
  full-width purple Approve Public button with a globe icon, which opens a "Publish to the
  public" confirm modal, once the version is curated (the modal is the email preview of ADR 0044: it shows the approval email with a box per recipient, and the Approve button inside it posts the action). Before that the button is disabled with
  "Available after the version is curated". Once approved, the card offers Clear Approved
  Public, folded behind a collapsed "Clear Approved Public" line that opens to a one-line
  explanation and a red outline button with an eye-slash icon, which opens a confirm modal
  (`#clear-public-modal`) stating the public loses access right away, logged-in catalog
  viewers keep it, and making it public again needs a new approval.
- **What's next** sits in the step it belongs to: the current step, or the Public approval
  card once the version is curated (`lifecycle.guidance_step_key`). It states the next move
  in one line, then lists the steps to take, based on the viewer's role:
  - Curator: the steps for this state, pointing at the step's button.
  - X's owner: "With the catalog's Curators. Master edits appear here only when a Curator pulls
    them in."
  - Archived item: curation is paused until a catalog Admin restores it.
  - Plain viewer: no guidance box.
- Actions the state blocks are shown disabled in their step with the reason, never hidden.
- **Your access** (`partials/curation-access.html`, built by
  `pipes/catalog/helpers/item_access.py:describe_item_access`): every role the viewer holds on
  the catalog, the item's section and the master, with the access group (or "Direct
  (creator)") that grants it, and a list of only the abilities the viewer has (abilities they
  lack are not listed). With none, the card says the viewer can view the item and that curating
  or editing needs a role on the catalog, its section or the master. A superuser is labelled as
  able to do everything.
- **Curated**, **Pending** and **Changes** tabs when both copies exist, plus the "master
  changed" notice with View diff and Pull in. View diff lists the leaf fields whose values
  differ between this catalog's copy and the master (`metadata_changes`, the same diff as the
  Changes tab), so a key stored as null on one side and missing on the other is not listed.
  When the fingerprints differ but no value does, the notice says only how empty fields are
  stored changed, and that pulling in is safe.
- For Curators: one form for editing the pending copy, ending with the history note and Save
  changes. For catalog Admins: Remove from catalog / Restore in the Actions menu.
- **History** tab (§6) in the Curation card, shown only to viewers who pass `can_see_pending`.

**URL names**: item page `mycatalog_model_detail` / `mycatalog_dataset_detail`
(`CatalogItemDetailView`); master page `mycatalog_model_master` / `_edit` / `_delete` and the
`mycatalog_dataset_*` equivalents (`CatalogMasterDetailView`, `CatalogMasterEditView`,
`CatalogMasterDeleteView`); lifecycle POSTs at `catalog_item_action`
(`CatalogItemActionView`), `catalog_item_add`, `catalog_item_remove`, `catalog_item_restore`.

**Redirects**: `/catalog/models/<pk>/edit/`, `/catalog/datasets/<pk>/edit/` and
`/catalogs/<catalog_pk>/items/<pk>/curate/` are served by `CatalogLegacyRedirectView`. The
`edit` routes redirect to the catalog item page. The `curate` route resolves to that catalog's
copy of the same entity, even when the shared pk moved to another catalog.

**Manage page** (`/catalogs/<pk>/manage/`, `CatalogDetailView`): a **curation overview** below the
Catalog Info card and above the section grids, with counts for Uncurated, In Curation, Published (of which Approved Public),
and Archived, plus a "N items have master changes waiting" line.
- Each count is a filter for the section grids below.
- Counts respect §8 for the viewer. An item counts under every stage in
  `{display_status, pending_update_status}`, so an item with a curated version and a pending
  update counts under Published and under its pending stage, and both filters show it.
- A section filter is included.
- Item cards stack, in the Browse badge style: `display_status`, then "Pending update ·
  <status>" when `pending_update_status` is set, then Approved Public (or a purple "Not Public"). "Master
  changed", Archived and Master retired markers sit on a row below.
- Browse and Manage list each section's items in the same order
  (`helpers/utils.py:item_sort_key`: the live copy's display name, else the entity name, then
  pk). Archived items use the same order.
- The add-item picker lists masters per §7.

**Models / Datasets lists** (`/catalog/models/`, `/catalog/datasets/`):
- **Logged in**: one row per master the user can see (`Entity`-bound, or with at least one
  catalog copy visible to them). Each row has status chips per visible catalog. The name links
  to the master page, or straight to the catalog copy when the user isn't `Entity`-bound and
  exactly one copy is visible. Configs in Flight is unchanged.
- **Anonymous**: redirected to login; public items are reached through Browse and the item pages.

**Deferred**: a cross-catalog "My Curation Work" page.

### 10. Other read-only surfaces

Catalog Browse, the `/catalog/` landing page, the Examples browser (ADR 0028), the assistant's
`search_catalog` tool and every `?q=` search read **`live_metadata` only** and apply §8.
Status-only rows (no live copy) appear only where §8 allows, and never contribute metadata to
search, Examples or the assistant.

One exception on Browse: a status-only card shows the description from `pending_metadata` to a
viewer who may see that item's pending content (the item's Curators, catalog Admins,
superusers), resolved for the whole page by `visibility.pending_visibility`. Everyone else sees
the card as status only. Names, types, facets and search on Browse stay live-only.

Browse cards and list rows, and the per-catalog status chips on the Models / Datasets lists
and the master page, show `display_status` (§2) and Approved Public, never the status of a
pending update: a curated version reads Published while an update to it is under
review. The chips mark such an update with "Update pending".

### 11. REST API (ADR 0019)

The same five read-only URLs. Each item in a response is one `CatalogItem` (a catalog copy):
- A `catalog` field.
- `metadata` is always the live copy, or `null` for a status-only row.
- `status` is `uncurated | in_curation | published`.
- `approved_public` and `has_pending_update` fields, and `logo` (the absolute URL of the hosted live logo, or `null`; `pending_logo` is never returned).
- `note` (history, which includes curator names and comments) is returned only to a caller who
  passes `can_see_pending` for that item (§6); it is `null` for everyone else, including
  anonymous callers, plain bound Viewers and logged-in viewers of a public catalog.
- Item detail returns 404 for an item the caller can't see.
- `?status=` takes the new values.

Pending content and masters are never returned. This is a breaking change with no
compatibility layer, since the API has no external consumers.

### 12. Curator notification email (ADR 0024)

The per-section, manual, admin-triggered button (ADR 0024) is unchanged. Qualifying items: those with a pending
copy (Uncurated or In Curation), and those with an active "master changed" notice.
"Published but not Approved Public" does not qualify. There is no `require_public_approval`
parameter. There are no automatic emails.

### 13. Data migration

The catalog tables are deployed with real data at catalog `0002_catalogitem_status`: one
`CatalogItem` per master, shared by every catalog listing it through `Catalog.items`,
grouped through `CatalogGroup.items`, with one `status` (`uncurated` / `in_curation` /
`curated`) for all of them, and pointing at a version through `entity_version`. One migration,
`0003_per_catalog_items`, takes that data to the per-catalog model in three phases inside a
single transaction:

1. **Add.** Every new `CatalogItem` field from §1, `catalog` as nullable,
   `Catalog.updated_at` / `updated_by`, and the `CatalogUngroupedScope` model.
2. **Split (`RunPython`).** Implemented by `migrate_shared_items` in
   `pipes/catalog/migrations/helpers/per_catalog_items.py`. For each existing `CatalogItem`, ordered by pk:
   - Find its catalogs (`Catalog.items`, ordered by pk).
   - **No catalog**: delete the `CatalogItem` row. The `Entity` and `EntityVersion` are kept,
     and X becomes a master at Version Initialized.
   - **First catalog**: reuse this row (keeping its pk, so URLs stay valid). **Each further
     catalog**: create a new row for the same entity.
   - Every row of the item maps the item's one old status:

     | Old status | New `status` | Metadata copy (`entity_version.metadata`) goes to |
     |---|---|---|
     | `uncurated` | `uncurated` | `pending_metadata` |
     | `in_curation` | `in_curation` | `pending_metadata` |
     | `curated` | `published` | `live_metadata` |

     Any other value maps to `uncurated`. The matching `*_fingerprint` is set to the
     fingerprint of that metadata.
   - `approved_public` starts False on every row; nothing in the deployed schema is approved
     public. `created_by` / `created_at` (added by/at) are copied from the original item, and
     `updated_at` is set to `created_at`.
   - `note` = original `CatalogItem.note` + one line
     `"<date> · system · Migrated from shared catalog item #<old pk>"`.
   - `group` = the first of the item's `CatalogGroup`s within that catalog by
     `(order, name)`, or null. A group from a catalog the item isn't in is ignored.
   - **Duplicate (catalog, entity) pairs** (two old items for the same entity in the same
     catalog): keep the most recently created item's row for that catalog. The others lose
     their link to that catalog, and their `note` plus a "Merged duplicate shared catalog item"
     line are appended to the kept row.

   When there was data, the step prints a report to the migration output: item counts before
   and after, rows created, rows per catalog, status counts before and after, items dropped as
   no-catalog (with those carrying a note), items in several groups of one catalog, duplicate
   pairs, the groups duplicate losers lose, and groups from another catalog. It ends with
   `SET CONSTRAINTS ALL IMMEDIATE` on PostgreSQL, since PostgreSQL refuses `ALTER TABLE` on a
   table with pending trigger events in the same transaction.
3. **Finalize.** Removes `Catalog.items`, `CatalogGroup.items` and
   `CatalogItem.entity_version`, makes `catalog` non-null, changes `entity` to PROTECT, and adds
   `unique_together ('catalog', 'entity')`.

**Dry run.** Restore a copy of the deployed database in the docker `app` container, run
`manage.py migrate catalog 0003`, and read the printed report.

**Single runner.** Migrations run from one runner, never concurrently from several containers.

**Reverse.** The migration reverses only while no `CatalogItem` rows exist; with data it raises
and changes nothing, since a shared item can't be rebuilt faithfully from per-catalog copies.
**A database snapshot taken immediately before deploy is the supported rollback.**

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


### Browse filters, publication badge, breadcrumbs, logos and landing page (2026-12-09, 2026-12-10)

`CatalogBrowseView` (`/catalogs/<pk>/`) has a Filters dropdown with Kind, Type, Status and
Visibility. Status is the displayed status (the option labels read Uncurated, In Curation and
Published for `uncurated`, `in_curation` and `published`; always all three for a logged-in
viewer, never for an anonymous one). Type options sit in a list limited to 10rem that scrolls
vertically (`.filter-scroll` in `catalog.css`). Visibility has the options Public ("Everyone on the
internet") and Private ("Catalog access required"), query `visibility=public|not_public`,
offered to every logged-in viewer and never to an anonymous one. These words are template text;
the stored values, `CatalogItemStatus` labels and filter logic are unchanged. An Approved Public
item shows a green "Public" badge with a globe icon (`k-status-public`); any other item shows a
purple lock "Private" badge (`k-status-private`), wherever the badge can appear. The curate
action's button reads "Publish Curated Version".

Breadcrumbs name each entity (`Catalog [<name>]`, `Tool [<name>]`, `Config [<name>]`, see the
breadcrumb rule in the architecture doc): Catalog Space / Catalogs / Catalog [name] / Browse,
Manage or `<Kind> [item name]` for catalog-scoped pages; a catalog config page runs Catalog Space
/ Tools or Datasets / Config [name]; master and list pages run Catalog Space / Models or
Datasets / ... The Browse page is `/catalogs/<pk>/` (`catalog_browse`) and the Manage page is
`/catalogs/<pk>/manage/` (`catalog_detail`).

Logos show on Browse (cards and a logo column in the list), on the Manage cards and in the
model and dataset lists (grid cards and a logo column in the Inventory table). An item without a
live copy shows its pending logo to the viewers who may see pending content
(`pending_visibility`); everyone else sees the default icon. In the Inventory a master the viewer
is bound to falls back to the master's own logo. A logo is a tile of fixed height whose width
follows the image (never forced square, up to three times its height).

The landing page (`MyCatalogView`) counts the models and datasets the viewer can see
(`visible_masters`, the Inventory's set), and orders Recent Catalogs, Models and Datasets by
`updated_at`, newest first.
