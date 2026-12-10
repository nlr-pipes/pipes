# ADR 0020 — Catalog Curator Role and Per-Catalog Curation

**Date:** 2026-10-21
**Updated:** 2026-10-21, 2026-10-30 (×2), 2026-10-31 (×2), 2026-11-01, 2026-11-06, 2026-11-09, 2026-11-22, 2026-11-23, 2026-11-24
**Status:** Accepted. The Curator role, the level ladder and the exact-match permission rule are current. Curator assignment follows ADR 0021 and ADR 0022; per-catalog status, visibility and the edit surfaces follow ADR 0029.

---

## Context

Curation of catalog items needs its own permission, distinct from catalog Admin: someone who
reviews and releases catalog copies of an item should not need full Admin, and being Admin
should not by itself confer the right to change an item's curation status. Curation status is
per catalog: the same entity curated in Catalog A has its own, independent status in Catalog B
(ADR 0029).

---

## Decision

### 1. Curator Role

A `Curator` `AccessRole` sits between Editor and Admin in the shared ladder:

| Name | Level | Description |
|------|-------|-------------|
| Viewer | 1 | |
| Contributor | 2 | |
| Editor | 3 | |
| Curator | **4** | Catalog curation only: may edit the pending copy and change the status of catalog items in the scope they are assigned to. |
| Admin | **5** | Full write access plus group management. |

Every call site that means "Admin" compares against level `5` (`min_level=5`,
`role.level >= 5`, `role__level__gte=5`, and `user_level_in_group()`'s superuser shortcut).
`sync_roles` seeds both rows, and `pipes/access/migrations/0002_curator_role_accessinvitation.py` performs the same
change for databases where `sync_roles` has not been re-run. Call sites that resolve Admin by
name are unaffected.

**Curation permission is exact-match, not threshold-based.** Every other role check is
`role.level >= min_level`. Curation is not: holding Admin does not grant the ability to change a
catalog item's curation status. A user must hold a `GroupMembership(role=Curator)` in an
`AccessGroup` bound to the scope being curated, checked by role name
(`pipes/catalog/helpers/utils.py:user_can_curate`). Catalog Admins grant curation explicitly,
including to themselves. Everything else (catalog metadata edit, delete, collaborator
management) keeps ladder semantics. `Entity`-level bindings are never consulted for curation: an
owner's Admin role on an entity grants no curation right in any catalog holding a copy of it.

Superusers retain the universal bypass used by every other permission check.

### 2. Curator Assignment and Scopes

Curator is a role on the ordinary Collaborators panel (ADR 0021). A group bound to a `Catalog`,
a `CatalogGroup` or a `CatalogUngroupedScope` (ADR 0022) with a Curator member grants curation
at that scope. There is no dedicated or auto-provisioned curator group and no name matching.

Three scopes, each a plain role+binding query:

| Scope | Function | Items covered |
|-------|----------|---------------|
| Catalog-wide | `user_can_curate(user, catalog)` | Every item in the catalog |
| `CatalogGroup` | `user_can_curate_group(user, catalog_group)` | Items whose `group` is that group |
| Ungrouped | `user_can_curate_ungrouped(user, catalog)` | Items with no group |

`user_can_curate_item(user, item)` (`pipes/catalog/helpers/visibility.py`) resolves one item: a
catalog-wide Curator, or the Curator of the item's own group, or (when the item has no group)
the Curator of the ungrouped scope. Because each item has at most one group, every item has one
answer to "who curates this?" (ADR 0029 §7). `user_can_curate_any_scope(user, catalog)` gates
whether curation controls are reachable on the Manage page.

Admin manages Curator assignment (Collaborators panel, resource-admin gate per ADR 0021).

### 3. Per-Catalog Status

Curation status lives on `CatalogItem.status`, one row per `(catalog, entity)`
(`curation_required` / `in_curation` / `version_curated`). Transitions, the live and pending
copies, and Approved Public are specified in ADR 0029 §1–§3.

### 4. Visibility

Visibility is specified in ADR 0029 §8. A viewer without a Curator or Admin role in a catalog
sees live copies only; RBAC-bound viewers also see in-progress items as status only.

### 5. Views

Curation happens on the catalog item page (`CatalogItemDetailView`, `mycatalog_model_detail` /
`mycatalog_dataset_detail`) through `CatalogItemActionView` (`catalog_item_action`): one form
edits the pending copy and changes status, scope-checked per item with `user_can_curate_item`.
The per-catalog Manage page (`/catalogs/<pk>/manage/`, `CatalogDetailView`) shows the curation overview
and one card grid per `CatalogGroup` plus a trailing "Ungrouped Items" section, each independently
gated: an Admin sees every section for oversight, a scoped-only Curator sees only their own
sections (including Archived), and a plain viewer sees live items read-only. Each section's
inline access area lists its own Curators and the catalog-wide Curators (tagged
`[Catalog-wide]`).

There is one page per catalog and no cross-catalog queue. The Manage button on
`catalog-browse.html` is visible to anyone who can reach the Manage page.

### 6. Access Control Summary

| Action | Required role |
|--------|--------------|
| View a live copy | Per ADR 0029 §8 |
| View in-progress items (status only) | RBAC binding on the catalog, a group, or the ungrouped scope |
| View pending content | Curator at the item's scope, catalog Admin, superuser |
| Edit pending copy, change status, Approved Public, pull in, discard | Curator or Admin at the item's scope (catalog, its `CatalogGroup`, or the ungrouped section); never `Entity` bindings |
| Edit master metadata | `Entity` binding at Editor (level 3) or higher |
| Add, archive, restore, remove items | Admin (level 5) on the catalog |
| Assign/revoke Curator | Admin (level 5) on the catalog (Collaborators panel) |
| See a section's curation controls | Admin (oversight) or Curator of that section |

---

## Consequences

- `AccessRole` Curator at level `4`; Admin at level `5`.
- Curation permission is a plain role+binding check at three scopes
  (`user_can_curate`, `user_can_curate_group`, `user_can_curate_ungrouped`), resolved per item by
  `user_can_curate_item`. Curator or Admin on a scope both curate that scope; a catalog-level
  Admin curates every item in the catalog, a `CatalogGroup` Admin only that group's items
  (ADR 0029 §7).
- `CatalogItem` carries the per-catalog status; the item serializers expose it as `status`
  (ADR 0019).
- Deferred: a cross-catalog "my curation queue" page and push notifications for pending curation
  work.
