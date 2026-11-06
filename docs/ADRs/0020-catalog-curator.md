# ADR 0020 — Catalog Curator Role and Per-Catalog Curation

**Date:** 2026-10-21
**Updated:** 2026-10-21, 2026-10-30 (×2), 2026-10-31 (×2), 2026-11-01, 2026-11-06
**Status:** Accepted (the dedicated-curator-group assignment mechanism, the three-scope
model including "ungrouped," and the bespoke Curation-page curator UI described in §1, §2,
§2b, §5, and §6 are superseded by ADR 0021 — see the note under each affected section; the
Curator=level-4/Admin=level-5 role-ladder renumbering is unaffected and remains authoritative
here)

---

## Context

ADR 0016 established a curation lifecycle for catalog items: a `status` field
(`submitted` → `in_curation` → `curated`) on `CatalogItem`, gated entirely behind the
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

*(The role-ladder renumbering below — Curator=level 4, Admin=level 5 — remains current and
authoritative. The dedicated-curator-group assignment mechanism and the
exact-match-by-group-name resolution it implies are superseded by ADR 0021 §1, which rewrites
`user_can_curate`/`user_can_curate_group` as a plain role+binding check with no dedicated or
auto-provisioned group and no name matching, while preserving the same "Admin never implies
Curator" guarantee described below.)*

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
and `myproject` — none of it conceptually different from a normal renumbering, since nothing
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

*(Superseded by ADR 0021 §1-2. There is no dedicated, auto-provisioned curator `AccessGroup`
and no bespoke "Manage Curators" UI — Curator is assigned through the same unified
Collaborators panel used for every other role on a Catalog/CatalogGroup, on any group bound
there. `CatalogCuratorAddView`/`CatalogCuratorRemoveView` and the generic-group carve-out they
describe below are deleted outright.)*

Curator is assignable at the Catalog level, as described in this section. §2b below
extends the same mechanism to two narrower scopes — per-`CatalogGroup` and the catalog's
ungrouped items — each with its own dedicated group following the identical pattern.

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

**`Curator` is still a selectable role on generic resource-access `AccessGroup` pages**
(`AccessGroupDetailView`'s add-member form, `AccessGroupMemberRoleUpdateView`'s role
picker) — by product decision, this ADR does not hide or reject it there. Assigning it
through a generic group has no curation effect, though: curation permission checks
(`user_can_curate`/`_group`/`_ungrouped`) only ever resolve one *specific, named* curator
group via `_find_curator_group`, never a broad "any group with a Curator membership bound
to this resource" scan — so a Curator-role membership created through any group other
than a catalog's own dedicated one (below) grants no actual curation rights.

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

### 2b. Three Curator Scopes: Catalog-wide, Per-`CatalogGroup`, Ungrouped

*(Superseded by ADR 0021 §1. The distinct "ungrouped items" scope and its dedicated group are
dropped entirely — ungrouped items are curatable only by a catalog-wide Curator, and
`user_can_curate_ungrouped` is removed. The remaining two scopes, catalog-wide and
per-`CatalogGroup`, persist, but as a plain role+binding check on whichever group is bound to
that resource, not a resolution by dedicated group name.)*

§2 describes the catalog-wide scope. Curator assignment is also available at two
narrower scopes, so a catalog's curation work can be split among different people per
section rather than requiring every curator to see the whole catalog:

1. **Catalog-wide** (§2, unchanged) — sees and can curate every section of the catalog.
   A strict superset of the other two scopes.
2. **Per-`CatalogGroup`** — one dedicated curator `AccessGroup` per `CatalogGroup`,
   bound via `GroupResourceBinding(content_type=CatalogGroup, object_id=catalog_group.pk)`,
   named `f'Curators of {catalog_group.catalog.name} / {catalog_group.name}'`. A user
   granted here sees and can curate only that group's items.
3. **Ungrouped** — a catalog's items that belong to no `CatalogGroup` need a curation
   home too. One dedicated curator `AccessGroup` per catalog for this pseudo-scope,
   bound via `GroupResourceBinding(content_type=Catalog, object_id=catalog.pk)` — the
   same target as the catalog-wide group (§2), disambiguated purely by name:
   `f'Curators of {catalog.name} (Ungrouped)'`. A user granted here sees and can curate
   only the catalog's ungrouped items.

**Why every curator-group lookup is exact-match on group name, not just
content-type/object-id.** Because the catalog-wide group and the ungrouped group are
both bound to the same `(Catalog, catalog.pk)` target, resolving "the dedicated curator
group for this catalog" by content-type/object-id alone would be ambiguous. Every lookup
(`_find_curator_group`, used by `user_can_curate`, `user_can_curate_group`,
`user_can_curate_ungrouped`, and each `get_or_create_*_curator_group` function) therefore
filters on content-type **and** object-id **and** the group's exact expected name.

**Who manages which scope.** A Catalog Admin (level 5 on the `Catalog`) manages curator
membership at all three scopes from the same per-catalog Curation page (§5) — there is no
separate "Group Admin" role that manages only its own group's curator list.
`CatalogGroupCuratorAddView`/`RemoveView` and `CatalogUngroupedCuratorAddView`/`RemoveView`
both check Admin against the **parent `Catalog`** (via `catalog_group.catalog` for the
group-scoped views), the same carve-out as §2's `CatalogCuratorAddView`/`RemoveView`.

**Page-level visibility vs. curation permission remain distinct, now per-section.**
`CatalogCurationView` computes, for every section (each `CatalogGroup` plus one trailing
"Ungrouped Items" section): `can_curate` (exact-match — catalog-wide curator, or a curator
scoped to this specific section; never satisfied by Admin alone) and `visible` (`is_admin
or can_curate`). A user who is Admin sees every section (oversight) but with no Edit
button unless `can_curate` is independently true for that section. A user who is neither
Admin nor catalog-wide curator sees **only** the sections where they hold a matching
scoped grant — other sections are omitted from the page entirely, not shown read-only.
`user_can_curate_any_scope(user, catalog)` (`True` if catalog-wide, ungrouped, or any of
the catalog's groups returns `True`) gates whether the Curation page is reachable at all,
and the "Curation" entry-point button on `catalog-browse.html` (§5).

**Each section's curator list shows both its own curators and the catalog's catalog-wide
curators.** Since a catalog-wide curator can also curate every section, a section's
"Manage Curators" panel (and the compact badge list on the curation page itself) lists
the section's own dedicated-group members plus the catalog-wide group's members, the
latter visually tagged `[Catalog-wide]` so it's clear they aren't scoped to that section
specifically.

**`CatalogItemCurateView`'s permission check (§5) resolves scope per item**, not just
per catalog: allowed if the user can curate catalog-wide, **or** the item belongs (within
this catalog) to a `CatalogGroup` the user can curate, **or** the item has no
`CatalogGroup` in this catalog and the user can curate the ungrouped scope. Still never
satisfied by Admin alone.

### 3. Per-Catalog Curation Status: `CatalogCurationItem`

A new model, independent of the existing `Catalog.items` / `CatalogGroup.items` M2M
relations, is the **sole** source of curation status in the app:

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

**`CatalogItem` carries no curation state of its own.** The original version of this ADR
kept a `status`/`note` pair on `CatalogItem` as an ingestion-time default and an
orphan-item visibility fallback; that field was removed outright in a follow-up revision
(migration `0005_remove_catalogitem_status_rename_curation_status`) once it became clear
a second, half-meaningful status field was more confusing than useful. `CatalogItem` is
now just the published record (entity, entity version, creator, note); every notion of
curation status — including the very first state a freshly-ingested item is in — lives
exclusively on `CatalogCurationItem`.

**A `CatalogCurationItem` row is created automatically**, defaulting to `Uncurated`, by an
`m2m_changed` signal receiver on `Catalog.items` (`pipes/catalog/signals.py`,
`seed_curation_item_on_catalog_items_add`) whenever an item is added to a catalog's
`items` M2M — via `CatalogUpdateView`'s reconciliation, config ingestion
(`_ingest_catalog_items()`), the Django admin, or any other code path. This is a signal
rather than a call added to each of those call sites individually, so no future addition
path can forget to create the row. An item that is never added to any `Catalog` has no
`CatalogCurationItem` row at all — there is no catalog for it to be curated in, and (per
§4) it is simply never visible to anyone but its own publisher/admins.

**`CatalogGroup` carries no separate status layer.** A `CatalogGroup` remains purely
organizational within its parent `Catalog`; status is tracked once per `(catalog, item)`,
not per `(group, item)`.

**Note field:** the curation note a curator writes when changing status is the
`CatalogCurationItem.note` field — distinct from, and unrelated to, the existing
`CatalogItem.note` (catalog-agnostic item metadata set at ingestion).

**Status transitions:** a Curator may move status in any direction
(`uncurated ↔ in_curation ↔ curated`), including reverting a `curated` item. There is no
separate "higher" permission required for reverts.

### 4. Visibility

`get_visible_catalog_items(user, kind, curated_only=True, catalog=None)` filters to
curated items entirely through `CatalogCurationItem` — an item is "curated" **in a given
catalog context** if its `CatalogCurationItem` row for that specific `(catalog, item)`
pair has `status=CURATED`. Views that render a single catalog's contents
(`CatalogDetailView`, `CatalogBrowseView`) pass `catalog=<that catalog>` and resolve
curated-ness against that catalog's own `CatalogCurationItem` row only — an item `curated`
in Catalog A and `uncurated` in Catalog B is visible on A's pages and hidden on B's,
independent of the other.

**Catalog-agnostic pages are the one deliberate exception.** `CatalogModelListView` and
`CatalogDatasetListView` (`/catalog/models/`, `/catalog/datasets/`) and their detail pages
list items across all catalogs with no single catalog in context — there is no single
per-catalog status to show. For these pages (`catalog=None`):

- **Visibility:** an item is visible if it is `curated` in **at least one** catalog the
  viewer can see (OR across catalogs the item belongs to). An item that belongs to **no**
  catalog at all (unlisted/orphan, per ADR 0012 §1) has no `CatalogCurationItem` row at
  all — there is no catalog for it to be "curated in" — so it is **never visible** under
  `curated_only=True`, not even to its own publisher via an entity-level binding. This is
  a deliberate simplification over the ADR's original design (which fell back to a global
  `CatalogItem.status` for this one case): once that field was removed (§3), there was no
  longer anything sensible to fall back to, and an unlisted item was never visible to
  anyone *but* its publisher/admins anyway (who reach it through `curated_only=False`
  admin paths, not this filter).
- **Status display:** the status badge/column is removed from these catalog-agnostic
  surfaces entirely, since "status" is no longer a single value for an item shown outside
  any specific catalog context. Status remains visible, as today, on pages that are
  entered from within a specific catalog.

### 5. Views

*(The Curation page portion of this section is superseded by ADR 0021 §2. The page no longer
builds or renders a bespoke curator-membership UI — every section's curator assignment reuses
the Catalog's or `CatalogGroup`'s own Collaborators panel, the same one used everywhere else;
there is no separate "Manage Curators" panel, and no per-scope dedicated curator group to
resolve read-only vs. provision. `CatalogItemEditView` and `CatalogItemCurateView` themselves,
described below, are unaffected by ADR 0021.)*

**`CatalogItemEditView` stays metadata-only and Admin-gated.** The existing
entity-scoped routes (`catalog_model_edit` at `/catalog/models/<pk>/edit/`,
`catalog_dataset_edit` at `/catalog/datasets/<pk>/edit/`) keep editing
`EntityVersion.metadata` exactly as ADR 0016 describes (schema-driven form, Admin-gated);
this view never had a status control to begin with, since `CatalogItem` carries none.
Metadata editing through this route is catalog-agnostic (an entity's metadata is the same
regardless of which catalogs reference it), so it correctly stays entity-scoped and
Admin-gated, unchanged. It remains the *only* metadata-editing entry point reachable
without a Curator grant.

**New `CatalogItemCurateView`**, catalog-scoped:

```
GET/POST  /catalogs/<catalog_pk>/items/<pk>/curate/
```

Handles `CatalogCurationItem.status` + `.note` for that one `(catalog, item)` pair
**and** the item's `EntityVersion.metadata`, saved together in one POST. Access requires
an exact-match `GroupMembership(role=Curator)` at the item's resolved scope (§2b) — not
metadata-editing Admin, and not Admin on the catalog in general.

The metadata half of this view reuses the exact same schema-driven form as
`CatalogItemEditView` (`pipes/family/common/metadata_form.py:build_metadata_form_fields`/
`apply_metadata_form_submission`, re-validated through a disposable `BaseValidator`
subclass before saving) — a deliberate, narrow widening of what Curator grants: a
reviewer correcting a typo or filling in a missing field while curating an item no longer
needs a separate Admin grant to do so, since both actions now live on the one page a
curator actually works from. This is **not** a change to `CatalogItemEditView` itself,
and does not grant Curator any of that view's other properties (it's still entity-scoped,
not catalog-scoped, and still Admin-only) — it is a second, independent metadata-editing
path with its own, narrower (Curator-at-this-item's-scope) gate, chosen deliberately over
merging the two views so each keeps exactly one permission model.

**New per-catalog Curation page**, `/catalogs/<pk>/curation/` (`catalog_curation`):

Two-column layout (`row g-4` → `col-lg-8`/`col-lg-4`, the same convention as
`catalog-detail.html`): the left column holds one card per **section** — one per
`CatalogGroup` (ordered the same as `CatalogDetailView`) plus a trailing "Ungrouped
Items" section; the right column holds the catalog-wide Curators card (Admin-only).
Each section is independently gated per §2b:

- **Curator assignment** (visible to Catalog Admins only, for every section including
  ones the Admin cannot personally curate): a "Manage Curators" button per section opens
  a panel to add/remove users from that section's dedicated curator group (§2b), backed
  by `CatalogCuratorAddView`/`RemoveView` (catalog-wide), `CatalogGroupCuratorAddView`/
  `RemoveView` (per-group), and `CatalogUngroupedCuratorAddView`/`RemoveView` (ungrouped).
- **Item curation list** (visible only within a section the viewer can curate, or to
  Admin for oversight with no Edit action): that section's items with their
  `CatalogCurationItem.status`, sorted so pending (`uncurated` / `in_curation`) items
  surface first, linking to `CatalogItemCurateView` for each item the viewer can curate.
- **Curator badges**: each section's header lists its own curators plus the catalog's
  catalog-wide curators (tagged `[Catalog-wide]`), per §2b.

A section the current viewer is neither Admin nor a curator of (at any scope) is omitted
from the page entirely — the `sections` list passed to the template only ever contains
sections that are `visible` for that viewer.

**Viewing this page never provisions a curator group.** `CatalogCurationView` resolves
each section's curator group via the read-only `find_curator_group`/
`find_group_curator_group`/`find_ungrouped_curator_group` (returns `None` if no curator
has ever been assigned at that scope), never the `get_or_create_*` variants — those stay
reserved for the Add views (§2b), the one place a curator is actually being granted.
`CatalogCuratorRemoveView`/`CatalogGroupCuratorRemoveView`/
`CatalogUngroupedCuratorRemoveView` likewise do a read-only lookup first and simply no-op
if the group doesn't exist, rather than creating it only to immediately delete a
membership from it. Before this, an Admin merely opening the Curation page (or an earlier
GET to this page at all, for any section) would silently create an empty, unused
`AccessGroup` + `GroupResourceBinding` for every `CatalogGroup` plus the ungrouped scope,
even when no curator was ever assigned — a group's existence is now a true signal that a
curator was actually granted there at some point.

This is a single page per catalog — there is no cross-catalog aggregated queue in this
ADR. A curator who curates multiple catalogs visits each catalog's own `/curation/` page.

**Entry point:** a top-level button on `catalog-browse.html` (alongside the admin-only
"Manage" button, same primary-blue `#0079C2` styling), visible to anyone who is either
Admin or Curator on that catalog — not on `catalog-detail.html` (the admin-management
page) and not inside any Admin-only dropdown, since Curators (who are not necessarily
Admins) need to reach this page from the page they actually use day-to-day, and Admins
still see it there too so they retain a UI path to curator assignment.

### 6. Access Control Summary

*(The "ungrouped" scope row and the "Assign/revoke Curator" row below are superseded by
ADR 0021 §1-2 — there is no ungrouped scope and no dedicated group to assign/revoke members
of; Curator is granted/revoked through the same Collaborators panel, and binding/unbinding row,
every other role on a Catalog/CatalogGroup uses. The remaining rows are unaffected.)*

| Action | Required role |
|--------|--------------|
| View item `curated` in this catalog | Any user (including anonymous for public catalogs) |
| View item `uncurated`/`in_curation` in this catalog | Admin (level 5) on this catalog, group, or entity |
| Edit item metadata, catalog-agnostic (`CatalogItemEditView`) | Admin (level 5) — any of catalog/group/entity bindings, unchanged from ADR 0016 |
| Change item status AND edit item metadata, in this catalog (`CatalogItemCurateView`) | Exact-match Curator `GroupMembership` at the item's resolved scope (catalog-wide, its `CatalogGroup`, or ungrouped) — **not** satisfied by Admin, and **not** by entity-level bindings |
| Assign/revoke Curator at any scope (catalog-wide, a `CatalogGroup`, or ungrouped) | Admin (level 5) on the parent catalog |
| View catalog's Curation page | Admin **or** Curator at any scope on that catalog |
| See a given section on the Curation page | Admin (all sections, oversight) **or** Curator of that specific section (catalog-wide or scoped) — other sections omitted entirely for a scoped-only curator |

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
  site in `catalog`, `comments`, `config`, `domain`, and `myproject`. Call sites that resolve
  Admin **by name** (`AccessRole.objects.filter(name='Admin')`) are unaffected.
- New model `CatalogCurationItem` (new migration, additive — no change to existing
  `Catalog.items`/`CatalogGroup.items` M2M fields). Originally backfilled from
  `CatalogItem.status`; a follow-up migration
  (`0005_remove_catalogitem_status_rename_curation_status`) removed the `CatalogItem`
  field entirely and renamed `CatalogCurationItem`'s own first-state value/label from
  `submitted`/`Submitted` to `uncurated`/`Uncurated`. An `m2m_changed` signal on
  `Catalog.items` (`pipes/catalog/signals.py`) seeds a new `(catalog, item)` pair's
  `CatalogCurationItem` row (defaulting to `Uncurated`) whenever an item is added to a
  catalog, from any code path.
- `CatalogItem` no longer carries any curation state. `pipes/catalog/serializers.py`'s
  `CatalogItemSlimSerializer` (and the `CatalogItemFullSerializer` that extends it) no
  longer includes a `status` field — API responses for a catalog item never show status;
  curation status is queried per-catalog via the `CatalogCurationItem`-backed `?status=`
  filter on the list/items endpoints instead (ADR 0019).
- `get_user_role_on_catalog_item()` is unchanged for non-curation permission checks
  (metadata edit, delete, etc.); a new, separate function (`user_can_curate`) is added for
  curation-specific permission (exact-match by role name, catalog-scoped, no entity
  fallback, no `level >=` comparison).
- `get_visible_catalog_items()` gains an optional `catalog=` parameter and filters to
  curated items entirely through `CatalogCurationItem`. Single-catalog callers
  (`CatalogDetailView`, `CatalogBrowseView`) pass `catalog=`; catalog-agnostic callers
  (`CatalogModelListView`, `CatalogDatasetListView` and their detail views, `CatalogView`
  landing page, the assistant's `search_catalog` tool) omit it and get OR-across-catalogs
  visibility, with no fallback for items in no catalog at all (§4) — these catalog-agnostic
  surfaces also drop the status badge/column.
- `CatalogItemEditView` and its template lose the status/note controls; status editing
  moves to a new `CatalogItemCurateView` at a catalog-scoped URL, which also renders and
  saves the item's schema-driven metadata (the same form/helpers as
  `CatalogItemEditView`) alongside status/note in one POST — a Curator can now edit
  metadata through this one page without a separate Admin grant.
- New page `/catalogs/<pk>/curation/` (`CatalogCurationView`), rewritten to render one
  section per `CatalogGroup` plus a trailing "Ungrouped Items" section (§2b, §5), with its
  entry-point button on `catalog-browse.html`.
- New, narrowly-scoped permission path, now at three scopes: a Catalog Admin may manage
  membership of the catalog-wide curator group (`CatalogCuratorAddView`/
  `CatalogCuratorRemoveView`), any `CatalogGroup`'s dedicated curator group
  (`CatalogGroupCuratorAddView`/`CatalogGroupCuratorRemoveView`), or the catalog's
  ungrouped-items curator group (`CatalogUngroupedCuratorAddView`/
  `CatalogUngroupedCuratorRemoveView`) — role fixed to Curator in every case, independent
  of the existing group-internal-Admin gate that governs all other group membership
  changes. All three add/remove view pairs render the shared
  `partials/curator-scope.html` partial (built from `pipes.catalog.utils.curator_scope_context`).
- `pipes/catalog/utils.py` gains `get_or_create_group_curator_group`,
  `get_or_create_ungrouped_curator_group`, `user_can_curate_group`,
  `user_can_curate_ungrouped`, and `user_can_curate_any_scope`, alongside the existing
  `get_or_create_curator_group`/`user_can_curate` — all built on shared private helpers
  (`_find_curator_group`, `_get_or_create_curator_group`,
  `_user_has_curator_membership`) that resolve a dedicated curator group by
  content-type + object-id + exact group name (§2b). It also gains read-only
  counterparts `find_curator_group`/`find_group_curator_group`/
  `find_ungrouped_curator_group` (thin wrappers over `_find_curator_group`, returning
  `None` rather than creating) used by `CatalogCurationView` and the three
  Curator-Remove views, so neither viewing the Curation page nor revoking a curator ever
  provisions a group — only an Add view does, since that's the only point a curator is
  actually being granted.
- `CatalogBrowseView`'s "Curation" entry-point button now gates on
  `user_can_curate_any_scope`, not just catalog-wide `user_can_curate`, so a curator
  scoped to only one `CatalogGroup` or the ungrouped scope also sees the button.
- **Deferred, not precluded by this data model:** a cross-catalog aggregated "my curation
  queue" view; push notifications (email/in-app) for pending curation work — this ADR's
  queue is pull-based (the per-catalog Curation page) only.
