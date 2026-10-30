# ADR 0020 — Catalog Curator Role and Per-Catalog Curation

**Date:** 2026-10-21
**Updated:** 2026-10-21
**Status:** Accepted

---

## Context

ADR 0016 established a curation lifecycle for catalog items: a `status` field
(`uncurated` → `in_curation` → `curated`) on `CatalogItem`, gated entirely behind the
generic Admin role (level 4) on the item's `CatalogGroup`, parent `Catalog`, or
underlying `Entity`.

Two gaps emerged from that design:

1. **Status is global, not per-catalog.** `CatalogItem.status` is a single field on the
   shared item row. The same `CatalogItem` can belong to multiple `Catalog`s (M2M), so a
   curator in Catalog A marking an item `curated` silently changes its visibility and
   status in Catalog B as well — even though Catalog B's own admins and curators had no
   part in that decision.
2. **Curation authority is not a distinct role.** Any Admin on a catalog can curate, and
   Admin on the underlying `Entity` (e.g. the project that produced the item) also grants
   curation rights via `get_user_role_on_catalog_item()`'s fallback chain. There is no way
   to grant someone the ability to curate without also granting them full Admin — nor a
   way to say "Admin here does *not* include curation unless explicitly granted."

This ADR introduces a dedicated **Curator** role and makes curation status per-catalog.

---

## Decision

### 1. Curator Role

A new `AccessRole` row is inserted into the existing ladder, between Editor and Admin —
and Admin's own level shifts up to make room:

| Name | Level | Description |
|------|-------|-------------|
| Viewer | 1 | unchanged |
| Contributor | 2 | unchanged |
| Editor | 3 | unchanged |
| Curator | **4** | Catalog curation only: may change a catalog item's curation status within catalogs they are explicitly assigned to curate. |
| Admin | **5** (was 4) | unchanged in meaning — full write access plus group management. |

**Admin's level moves from 4 to 5 app-wide.** This is a deliberate choice, made after
weighing it against an out-of-band level (e.g. `0`) that would have avoided touching
anything outside the catalog app. The out-of-band option was rejected because keeping
Curator inside the ordinary ladder is simpler to reason about and matches how every other
role in the app already behaves (one shared `AccessRole` table, one shared level space,
used identically across projects, configs, and catalogs — see ADR 0003). The cost is a
one-time sweep: every existing call site that compared a role's level against the literal
`4` to mean "Admin" (`min_level=4`, `role.level >= 4`, `role__level__gte=4`, and the
`user_level_in_group()` superuser shortcut that returned `4`) is updated to `5`. This
touches roughly 40 call sites across `access`, `catalog`, `comments`, `config`, `domain`,
and `myspace` — none of it conceptually different from a normal renumbering, since nothing
else in the app encodes "Admin" except by comparing against `AccessRole.level`.

**Curation permission is exact-match, not threshold-based.** Every other role check in
the app is `role.level >= min_level` (a higher role automatically satisfies a lower
requirement) — and ladder convention would ordinarily mean Admin(5) also satisfies a
Curator(4) check. Curation-status-changing permission is deliberately **not** that:
holding Admin does **not** by itself grant the ability to change a catalog item's
curation status, regardless of level. A user must hold a `GroupMembership(role=Curator)`
specifically, in a group bound to the catalog being curated — checked by role **name**,
not by a `level >=` comparison (`pipes.catalog.utils.user_can_curate`). This is
intentional — catalog Admins must explicitly grant curation, including to themselves;
Admin does not imply Curator for this one action. Every other action in the app
(including the catalog's own metadata edit, delete, and collaborator management) keeps
normal ladder semantics; only the status-change action in `CatalogItemCurateView` uses
the exact-match check. Opening the per-catalog Curation page itself (§5) is a regular
ladder-convention check — Admin can open it too, since granting curators is an Admin
action performed from that page.

`GroupMembership.role` is unchanged — still a single FK per `(user, group)` row. A user
who needs both Admin (on one group) and Curator (on another) holds two separate
`GroupMembership` rows in two different groups, each bound to the relevant resource via
the existing `GroupResourceBinding` mechanism. This requires no changes to
`GroupMembership`, `AccessGroup`, or `GroupResourceBinding`.

The entity-level fallback in `get_user_role_on_catalog_item()` (step 3-4: `Entity`
`UserResourceBinding` / `GroupResourceBinding`) is **not** consulted for curation. A
project owner's Admin role on their own entity never grants curation rights in any
catalog that entity's items end up in. This closes a leak that the per-catalog
redesign (§3 below) would otherwise reintroduce: entity access isn't scoped to any one
catalog, so letting it grant curation would let one catalog's entity-owner affect
curation state in every other catalog that happens to include the same item.

Superusers retain their existing universal bypass — consistent with every other
permission check in the app; this ADR does not introduce a superuser-specific carve-out.

### 2. Curator Assignment: Dedicated Per-Catalog Group

Curator is assignable at the **Catalog level only** in this ADR (not `CatalogGroup`-level
— deferred, see Consequences).

Each `Catalog` gets one auto-provisioned, system-managed `AccessGroup` the first time a
curator is assigned to it — e.g. named `"Curators of {catalog.name}"` — bound to the
catalog via the existing `GroupResourceBinding` mechanism (`content_type=Catalog`). This
group exists purely to hold `GroupMembership(role=Curator)` rows; it is not exposed in
the general Access Groups UI as something a user browses or joins independently.

**Why a dedicated group, not ad hoc group selection:** letting a Catalog Admin add
Curator to an *arbitrary* existing group would mean picking from groups that may serve
other, unrelated purposes (e.g. a group also bound to a project), muddying what that
group's membership actually grants. A dedicated per-catalog group keeps the
Curator-assignment UI simple (a flat list of users, add/remove) and isolates this
mechanism's permission carve-out (below) to a well-defined, single-purpose group.

**Permission carve-out.** Normally, adding/removing a `GroupMembership` or changing a
member's `role` requires being Admin *within that `AccessGroup`* itself
(`user_level_in_group(user, group) >= 5` — see `AccessGroupMemberRoleUpdateView`,
`AccessGroupDetailView`). That check is independent of any resource the group is bound
to. For the auto-provisioned curator group specifically, this ADR adds an alternate path:
a user who is Admin on the **Catalog** (via `user_has_role_on_object(user, catalog,
min_level=5)`, unaffected by this ADR beyond the level renumbering) may add or remove
members of that catalog's dedicated curator group via `CatalogCuratorAddView` /
`CatalogCuratorRemoveView`, and may only ever set their role to Curator in that group (no
other role is assignable through this path — the role is hardcoded server-side, never
read from the request). This is a new, narrowly-scoped permission check in the catalog
app — it does not change `AccessGroupMemberRoleUpdateView` or any other existing
group-membership view.

### 3. Per-Catalog Curation Status: `CatalogCurationItem`

A new model, independent of the existing `Catalog.items` / `CatalogGroup.items` M2M
relations:

```python
class CatalogCurationItem(models.Model):
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    catalog      = models.ForeignKey(Catalog, on_delete=models.CASCADE, related_name='curation_items')
    item         = models.ForeignKey(CatalogItem, on_delete=models.CASCADE, related_name='curation_entries')
    status       = models.CharField(max_length=20, choices=Status.choices, default=Status.UNCURATED)
    note         = models.TextField(blank=True)
    curated_by   = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    curated_at   = models.DateTimeField(null=True)

    class Meta:
        unique_together = ('catalog', 'item')
```

This is **not** a `through` model on the existing `Catalog.items` M2M — converting an
existing auto-generated M2M join table to a custom `through` model requires Django to
reconcile/replace that table, which is a materially riskier migration against a deployed
database with existing rows. `CatalogCurationItem` is additive: a plain `CreateModel`
migration, with no change to `Catalog.items` or `CatalogGroup.items`.

**Backfill:** a data migration creates one `CatalogCurationItem` row for every existing
`(catalog, item)` pair currently reachable via `Catalog.items`, copying that item's
current `CatalogItem.status` value as the starting per-catalog status. No rows are
dropped; the migration is additive and reversible.

**Going forward, a `CatalogCurationItem` row is created automatically** by an
`m2m_changed` signal receiver on `Catalog.items` (`pipes/catalog/signals.py`,
`seed_curation_item_on_catalog_items_add`), seeded from the item's current
`CatalogItem.status`, whenever an item is added to a catalog's `items` M2M — via
`CatalogUpdateView`'s reconciliation, config ingestion (`_ingest_catalog_items()`), the
Django admin, or any other code path. This is a signal rather than a call added to each
of those call sites individually, so no future addition path can forget to create the
row.

**`CatalogItem.status` and `CatalogItem.note` are retained, unchanged in shape, but their
role changes:** they become ingestion-time defaults only. `_ingest_catalog_items()`
requires no change — new items are still created with `status=UNCURATED`. When an item is
subsequently added to a `Catalog` (new or existing), a `CatalogCurationItem` row is
created for that `(catalog, item)` pair, seeded from `CatalogItem.status`. After that
point, `CatalogItem.status` is never read or written again by curation flows —
all curation-facing views read/write `CatalogCurationItem`.

**`CatalogGroup` carries no separate status layer.** A `CatalogGroup` remains purely
organizational within its parent `Catalog`; status is tracked once per `(catalog, item)`,
not per `(group, item)`.

**Note field:** the curation note a curator writes when changing status is the
`CatalogCurationItem.note` field — distinct from, and unrelated to, the existing global
`CatalogItem.note` (catalog-agnostic item metadata set at ingestion, untouched by this
ADR).

**Status transitions:** a Curator may move status in any direction
(`uncurated ↔ in_curation ↔ curated`), including reverting a `curated` item. There is no
separate "higher" permission required for reverts.

### 4. Visibility

`get_visible_catalog_items(user, kind, curated_only=True)` changes its curation filter
from a flat `status=CURATED` predicate on `CatalogItem` to a per-catalog join: an item is
"curated" **in a given catalog context** if its `CatalogCurationItem` row for that
specific `(catalog, item)` pair has `status=CURATED`. Views that render a single catalog's
contents (`CatalogDetailView`, `CatalogBrowseView`) resolve curated-ness against that
catalog's own `CatalogCurationItem` row only — an item `curated` in Catalog A and
`uncurated` in Catalog B is visible on A's pages and hidden on B's, independent of the
other.

**Catalog-agnostic pages are the one deliberate exception.** `CatalogModelListView` and
`CatalogDatasetListView` (`/catalog/models/`, `/catalog/datasets/`) and their detail pages
list items across all catalogs with no single catalog in context — there is no single
per-catalog status to show. For these pages only:

- **Visibility:** an item is visible if it is `curated` in **at least one** catalog the
  viewer can see (OR across catalogs the item belongs to). An item that belongs to **no**
  catalog at all (unlisted/orphan, per ADR 0012 §1) has no `CatalogCurationItem` row to
  check — there is no catalog for it to be "curated in" — so this one case falls back to
  the item's own ingestion-time `CatalogItem.status`, keeping an unlisted item visible to
  its own publisher the same way it always was.
- **Status display:** the status badge/column is removed from these catalog-agnostic
  surfaces entirely, since "status" is no longer a single value for an item shown outside
  any specific catalog context. Status remains visible, as today, on pages that are
  entered from within a specific catalog.

### 5. Views

**`CatalogItemEditView` becomes metadata-only.** The existing entity-scoped routes
(`catalog_model_edit` at `/catalog/models/<pk>/edit/`, `catalog_dataset_edit` at
`/catalog/datasets/<pk>/edit/`) keep editing `EntityVersion.metadata` exactly as ADR 0016
describes (schema-driven form, Admin-gated), but the status field and `CatalogItem.note`
field are removed from this view and its template. Metadata editing is catalog-agnostic
(an entity's metadata is the same regardless of which catalogs reference it), so it
correctly stays entity-scoped and Admin-gated, unchanged.

**New `CatalogItemCurateView`**, catalog-scoped:

```
GET/POST  /catalogs/<catalog_pk>/items/<pk>/curate/
```

Handles only `CatalogCurationItem.status` + `CatalogCurationItem.note` for that one
`(catalog, item)` pair. Access requires an exact-match `GroupMembership(role=Curator)`
resolved against that specific catalog (§1) — not metadata-editing Admin, and not Admin
on the catalog in general. Splitting this into its own view (rather than merging status
controls into the existing edit page) keeps each view's permission check to exactly one
kind of role, rather than one form mixing two different, independently-gated sections.

**New per-catalog Curation page**, `/catalogs/<pk>/curation/` (`catalog_curation`):

Combines two sections on one page, each independently gated:

- **Curator assignment** (visible to Catalog Admins only): add/remove users from the
  catalog's dedicated curator group (§2).
- **Item curation list** (visible to anyone holding Curator on this catalog): every item
  in the catalog with its `CatalogCurationItem.status`, filterable/sortable so pending
  (`uncurated` / `in_curation`) items are easy to find, linking to
  `CatalogItemCurateView` for each item.

This is a single page per catalog — there is no cross-catalog aggregated queue in this
ADR. A curator who curates multiple catalogs visits each catalog's own `/curation/` page.

**Entry point:** a top-level button on `catalog-browse.html` (alongside the admin-only
"Manage" button), visible to anyone who is either Admin or Curator on that catalog — not
on `catalog-detail.html` (the admin-management page) and not inside any Admin-only
dropdown, since Curators (who are not necessarily Admins) need to reach this page from
the page they actually use day-to-day, and Admins still see it there too so they retain a
UI path to curator assignment.

### 6. Access Control Summary

| Action | Required role |
|--------|--------------|
| View item `curated` in this catalog | Any user (including anonymous for public catalogs) |
| View item `uncurated`/`in_curation` in this catalog | Admin (level 5) on this catalog, group, or entity |
| Edit item metadata (`CatalogItemEditView`) | Admin (level 5) — any of catalog/group/entity bindings, unchanged from ADR 0016 |
| Change item status in this catalog (`CatalogItemCurateView`) | Exact-match Curator `GroupMembership`, resolved against this catalog only — **not** satisfied by Admin, and **not** by entity-level bindings |
| Assign/revoke Curator on a catalog | Admin (level 5) on that catalog |
| View catalog's Curation page | Admin **or** Curator on that catalog |

---

## Consequences

- New `AccessRole` row: Curator, level `4`; existing Admin row's level changes from `4` to
  `5`. `sync_roles` updated to seed both. A data migration
  (`pipes/access/migrations/0002_curator_role.py`) performs the same change for databases
  where `sync_roles` hasn't been re-run.
- Every call site across the app that compared a role's level against the literal `4` to
  mean Admin is updated to `5` — `pipes/access/utils.py` (`user_level_in_group`'s
  superuser shortcut, `collaborators_context`, `last_admin_check`), the `access` app's
  group-management views, and every `min_level=4` / `role.level >= 4` / `role__level__gte=4`
  site in `catalog`, `comments`, `config`, `domain`, and `myspace`. Call sites that resolve
  Admin **by name** (`AccessRole.objects.filter(name='Admin')`) are unaffected.
- New model `CatalogCurationItem` (new migration, additive — no change to existing
  `Catalog.items`/`CatalogGroup.items` M2M fields); data migration backfills one row per
  existing `(catalog, item)` pair from the item's current `CatalogItem.status`. An
  `m2m_changed` signal on `Catalog.items` (`pipes/catalog/signals.py`) keeps new
  `(catalog, item)` pairs seeded going forward.
- `CatalogItem.status` and `CatalogItem.note` remain on the model, unchanged in shape, but
  are no longer read/written by any curation flow after an item's first catalog
  assignment — they are ingestion-time defaults only. The one exception is visibility for
  an item that belongs to no catalog at all, which still reads `CatalogItem.status`
  directly since there is no catalog context for a `CatalogCurationItem` row to exist in.
- `get_user_role_on_catalog_item()` is unchanged for non-curation permission checks
  (metadata edit, delete, etc.); a new, separate function (`user_can_curate`) is added for
  curation-specific permission (exact-match by role name, catalog-scoped, no entity
  fallback, no `level >=` comparison).
- `get_visible_catalog_items()` gains an optional `catalog=` parameter and changes its
  curated-filter join from `CatalogItem.status` to `CatalogCurationItem`. Single-catalog
  callers (`CatalogDetailView`, `CatalogBrowseView`) pass `catalog=`; catalog-agnostic
  callers (`CatalogModelListView`, `CatalogDatasetListView` and their detail views,
  `CatalogView` landing page, the assistant's `search_catalog` tool) omit it and get
  OR-across-catalogs visibility; these catalog-agnostic surfaces also drop the status
  badge/column.
- `CatalogItemEditView` and its template lose the status/note controls; status editing
  moves to a new `CatalogItemCurateView` at a catalog-scoped URL.
- New page `/catalogs/<pk>/curation/` (`CatalogCurationView`) and its entry-point button
  on `catalog-detail.html`.
- New, narrowly-scoped permission path: a Catalog Admin may manage membership of that
  catalog's auto-provisioned curator group (`CatalogCuratorAddView`/
  `CatalogCuratorRemoveView`, role fixed to Curator), independent of the existing
  group-internal-Admin gate that governs all other group membership changes.
- **Deferred, not precluded by this data model:** `CatalogGroup`-level Curator assignment
  (per-group dedicated curator groups, following the same pattern as §2); a cross-catalog
  aggregated "my curation queue" view; push notifications (email/in-app) for pending
  curation work — this ADR's queue is pull-based (the per-catalog Curation page) only.
