# Merge Catalog Curation into Catalog Manage

**Date:** 2026-11-09
**Status:** Approved for planning

## Intent and why

`/catalogs/<pk>/` (Manage) and `/catalogs/<pk>/curation/` (Curation) are two
separate pages over the same catalog-group structure, with overlapping
responsibilities: both list items per CatalogGroup/ungrouped, both manage
per-section access groups (Manage via a modal, Curation via an inline panel),
and both show catalog-wide collaborators. The user finds this duplicative and
wants one page. The merge also gives non-admin section-scoped curators one
place to both see their section's items and curate them, instead of a
separate route.

## Goals

- One URL (`/catalogs/<pk>/`, `catalog_detail`) for both catalog
  administration (item membership, groups, visibility) and curation
  (status/approval review, per-section access, curator notifications).
- Visual consistency with Browse: each group/ungrouped section renders as a
  card grid (browse-style item cards with kind + status badges), not a table.
- Keep all existing capabilities — nothing currently reachable via Manage or
  Curation is dropped.
- Non-admin users who can curate at least one section (catalog-wide,
  CatalogGroup, or CatalogUngroupedScope) can reach the merged page and act
  on their scope, same as they could reach `/curation/` today.

## Non-goals / anti-goals

- Not changing the underlying RBAC/curation data model (`CatalogCurationItem`,
  `CatalogGroup`, `CatalogUngroupedScope`, the three-scope curator check) —
  this is a view/template consolidation, not an ADR 0020/0021/0022 redesign.
- Not changing `CatalogItemCurateView`/`catalog-item-curate.html` (the actual
  per-item curate form) — only the page that links into it.
- Not touching `CatalogBrowseView`/`catalog-browse.html` beyond retargeting
  its "Curation" button; browse's own layout and the public/anonymous
  browsing paths are unaffected.
- Not redesigning the item picker modal, autosave mechanism, or visibility
  radio card — reused as-is, just restyled where the card grid replaces the
  table.

## Decisions made in conversation

1. **Retire `/catalogs/<pk>/curation/` entirely.** Delete
   `CatalogCurationView`, `catalog-curation.html`, and the `catalog_curation`
   URL/view wiring. `catalog-item-curate.html`'s breadcrumb/back-link points
   at `catalog_detail` instead. No redirect shim — this is an internal nav
   link change, not a bookmarked/external URL (unlike the ADR 0026
   `catalog_config_record_*` retirement, which the user explicitly modeled
   this after).

   On Browse, collapse the separate "Curation" (`is_curator`) and "Manage"
   (`is_admin`) buttons into a single button pointing at `catalog_detail`:
   shown whenever `is_admin or is_curator` is true, labeled "Manage" (since
   that's now where curation lives), since `is_admin` already implies
   `is_curator` and the two buttons would otherwise be identical duplicates
   for every admin. A non-admin section-scoped curator, who had a
   "Curation" button but no "Manage" button before, now gets this one
   "Manage" button instead.
2. **Keep admin item-membership editing**, now rendered as cards. Each
   group/ungrouped section's add/remove-item editing (picker modal,
   autosave POST to `catalog_update`) stays, restyled: cards get a small
   remove (×) control (replacing the table row's trailing × button) and the
   section keeps its "Add Items" button below the grid.
3. **Catalog-wide Collaborators becomes the inline panel** (same
   `partials/curation-section-access.html` style used today for groups),
   replacing the existing modal-triggered card on Manage. This card, plus a
   new **Notify Curators** card (moved from Curation's right column
   verbatim — same preview/confirm JS, same two endpoints) go directly below
   it in the right column.
4. **Per-group and ungrouped sections gain the inline access panel** that
   Curation already renders per section (`curation-section-access.html`),
   placed inside each section's card below its item grid — replacing
   Manage's current "Group Collaborators" modal-trigger button entirely.
5. **Visibility scoped by role — keeps Manage's existing "visible catalog ⇒
   read-only page" floor, and layers curator scoping on top:**
   - `is_admin` (superuser or Admin/level-5 on the Catalog): sees everything
     — catalog info, visibility, every section (even empty/no-access-group
     sections), full item editing, catalog-wide access panel, Notify
     Curators, Record Info, Comments.
   - A non-admin who can curate at least one section (catalog-wide curator,
     or scoped to a specific CatalogGroup/CatalogUngroupedScope): sees only
     the sections they're scoped to (others omitted, not shown read-only —
     same as Curation's current behavior) with their section's inline
     access panel (read-only, since `collaborators_context`'s `is_admin`
     flag gates the attach/detach/create controls) and the curate (pencil)
     action into `CatalogItemCurateView`, but **no** item add/remove editing
     (membership changes stay Admin-only) and no catalog
     info/visibility/Notify Curators/catalog-wide access cards. Record Info
     and Comments still render (unconditional today; Comments self-gates
     posting via `CommentPanelMixin`'s own Contributor+ check).
   - Any other user who can merely **view** the catalog (`get_visible_catalogs`
     — e.g. a plain Viewer binding, or visibility into a public catalog):
     keeps today's Manage behavior exactly — a fully read-only page (catalog
     info, every group/ungrouped section as read-only item cards, Record
     Info, Comments), no access panels, no curation controls, no
     `PermissionDenied`. This preserves the "nothing dropped" goal — unlike
     `CatalogCurationView`, the merged page's permission floor is "can view
     the catalog," not "can curate something."
   - A user with no visibility into the catalog at all: `get_object_or_404`
     against `get_visible_catalogs(request.user)` 404s, matching today's
     `CatalogDetailView`.
   - A superuser bypass applies everywhere `is_admin` is checked, consistent
     with the rest of the codebase's permission pattern.
   - The catalog-wide-curator roster (shown today in the per-group
     collaborators modal's `catalog_wide_curators` block, and in Curation's
     dedicated non-admin "Catalog-wide Curators" card) is **dropped**, not
     carried over — accepted as a minor simplification. The per-group inline
     access panel already shows which access groups/members are bound to
     that section, which is the practically useful information.
6. **Card grid restyle.** Each section (group or ungrouped) renders its
   items using `catalog-card-grid`/`catalog-model-card` (from
   `catalog.css`, shared with Browse) instead of Manage's current
   `<table>`. Each card shows: name, kind badge (Model/Dataset, same
   colors as Browse), status badge (Curated/In Curation/Uncurated, same
   colors as today's table badges), the "Approved for Public" badge when
   set, and a truncated description — i.e. Browse's card content plus the
   status/approved badges Curation's table carried. For an admin, the card
   additionally carries the remove (×) control described in decision 2.
   List view (table) toggle is **not** carried over — Browse has a
   list/grid toggle; Manage's merged page only needs the grid look the user
   asked for, so no list-view toggle is added here.

   **Card click target**, resolved after a second builder-check round:
   unlike Browse (where every card is an unconditional `<a>` to the item's
   detail page), a merged-page card links to the item detail page only
   when the current viewer could actually open it without a 404 —
   mirroring ADR 0026's Inventory `.detail_viewable` gate (curated and
   reachable, or superuser, or role ≥ Admin on the catalog). `CatalogDetailView`
   computes this per item the same way `CatalogModelListView`/
   `CatalogDatasetListView` already do. When not detail-viewable, the card
   renders as a static (non-link) container — same as today's Manage/
   Curation tables, which never link item names anywhere. The ×
   (admin remove) and pencil (curator curate-link) overlay controls are
   separate clickable elements layered on the card regardless of whether
   the card itself is a link, so an admin can always remove an item and a
   scoped curator can always reach `CatalogItemCurateView` even when the
   card body isn't a link.

## What's left to the builder

- Exact card markup/CSS tweaks to fit a remove-× affordance and a status +
  approved-badge row onto the existing `.catalog-model-card` without
  breaking Browse's own (unchanged) use of that class — e.g. whether the ×
  becomes an absolutely-positioned corner control or an inline element,
  following whatever is least invasive to shared CSS.
- Whether `CatalogDetailView` absorbs `CatalogCurationView`'s query/context
  logic by extending the existing view class or by composing the two
  sets of context-building code; either is fine as long as the resulting
  `get()` implements decision 5's visibility rules and the template gets a
  single coherent context (sections list with `access`/`can_curate`/items,
  plus the existing catalog-info/visibility/groups-for-admin context).
  Follow the existing `CatalogCurationView` docstring's section-building
  logic as the reference implementation for the curator-scoping parts.
- Final right-column card ordering (Visibility → Collaborators → Notify
  Curators → Record Info → Comments is the straightforward carry-over
  of both pages' existing orders; adjust only if it reads badly in
  practice).
- Updating `pipes/catalog/tests/` for the removed `CatalogCurationView` and
  the expanded `CatalogDetailView` permission matrix (admin / scoped
  curator / neither), plus the ADR and CLAUDE.md/project-docs updates
  required by CLAUDE.md §5 (ADR 0020-0022 references to the curation page's
  own route and the `/catalogs/<pk>/curation/` URL need updating to describe
  the merged page).
