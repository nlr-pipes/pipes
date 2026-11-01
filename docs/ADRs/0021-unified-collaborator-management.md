# ADR 0021 — Unified Collaborator Management for Catalog and CatalogGroup

**Date:** 2026-10-31
**Updated:** 2026-11-01
**Status:** Accepted

---

## Context

Access-group management on `Catalog` and `CatalogGroup` has accumulated three separate,
inconsistent mechanisms, surfaced through a user complaint during real usage:

1. **Attaching a group requires leaving the page first.** The "Add a Group" control on
   a Catalog/CatalogGroup's Collaborators panel (`partials/collaborators.html`,
   `pipes/access/utils.py:collaborators_context`) only offers a `<select>` of groups the
   acting admin already belongs to — creating a new group requires navigating away to
   `/access/groups/create/`, creating it there, then returning.
2. **The group picker is ambiguous and can cause real misconfiguration.** Because
   attaching a group only shows a dropdown with no visible membership, an admin can pick
   the wrong group — one that looks similar, or one they forgot already has unrelated
   members — and grant unintended people access. This is a workflow problem, not a bug in
   the permission checks themselves: nothing stops the *wrong* group from being
   legitimately and correctly bound.
3. **Curator-role assignment is a completely separate, bespoke mechanism** (ADR 0020).
   A catalog's Curator grants live in auto-provisioned, specially-named `AccessGroup`s
   ("Curators of X", "Curators of X / Y", "Curators of X (Ungrouped)") that the
   permission checks (`pipes.catalog.utils.user_can_curate`/`_group`/`_ungrouped`) find
   by **exact name match**, not by role. These groups are managed through a bespoke
   "Manage Curators" modal (`partials/curator-scope.html`) that looks and behaves nothing
   like the generic Collaborators panel used for every other role — despite being, under
   the hood, the exact same `AccessGroup`/`GroupMembership`/`GroupResourceBinding` tables.
   Worse: nothing in the codebase actually hides these auto-named groups from the
   generic "Add a Group" picker (the claim in ADR 0020 that they're hidden is stale/
   aspirational), so they already leak into problem #2's ambiguous list today.
4. **Removing a group is a dead end.** A Catalog/CatalogGroup management page has no way
   to unbind a *curator*-role group at all (no equivalent of the regular Collaborators
   panel's revoke button), and the generic group-delete page
   (`AccessGroupDeleteView`/`access-group-confirm-delete.html`) only reports *how many*
   resources block the delete, never *which* ones or what role the group holds there.

This ADR redesigns collaborator management for `Catalog` and `CatalogGroup` only. Other
resource types that share the same `collaborators_context`/`partials/collaborators.html`
pattern — `Entity` (via `pipes.domain`) and `ConfigRecord` (via `pipes.config`) — are
explicitly out of scope and keep their current UI entirely unchanged.

---

## Decision

### 1. Curator becomes a normal role — no dedicated groups, no name matching

The entire dedicated-group mechanism in `pipes/catalog/utils.py` (`_find_curator_group`,
`_get_or_create_curator_group`, `get_or_create_curator_group`,
`get_or_create_group_curator_group`, `get_or_create_ungrouped_curator_group`,
`find_curator_group`, `find_group_curator_group`, `find_ungrouped_curator_group`,
`_catalog_wide_curator_group_name`, `_catalog_group_curator_group_name`,
`_ungrouped_curator_group_name`, `curator_scope_context`) is removed. Curator becomes
**just another role**, assignable through the exact same Collaborators panel as
Admin/Editor/Contributor/Viewer, on any group bound to a Catalog or CatalogGroup.

`user_can_curate(user, catalog)` and `user_can_curate_group(user, catalog_group)` are
rewritten as a plain role+binding check, structurally identical in shape to every other
role check in the app (`get_user_role_on_object`'s pattern) — "is there a
`GroupMembership(role__name='Curator')` in a group with a `GroupResourceBinding` to this
resource" — with **no name requirement at all**. Superuser bypass is retained.

**Admin still does not imply Curator.** This exact-match carve-out from ADR 0020 §1 is a
deliberate security decision, independent of the old dedicated-group mechanism, and is
preserved unchanged: the new check is still `role__name='Curator'` exactly, never a
`level >=` comparison, so holding Admin on the same binding never satisfies it.

**The distinct "ungrouped items" curator scope is dropped.** Under the old mechanism,
"curate only this catalog's items that aren't in any CatalogGroup" was faked by binding a
dedicated group to the Catalog itself, disambiguated from the catalog-wide group purely
by name. There is no real resource to bind a group to for "the ungrouped bucket" once
name-based disambiguation goes away, and introducing a new sentinel object for it isn't
justified by actual need. Ungrouped items are now curatable only by a catalog-wide
Curator; `user_can_curate_ungrouped` is removed. `user_can_curate_any_scope(user,
catalog)` becomes "catalog-wide OR any of the catalog's `CatalogGroup`s."

`CatalogItemCurateView._can_curate_item` is updated accordingly: catalog-wide Curator, OR
Curator on one of the item's `CatalogGroup`s within this catalog; an item in no group can
only be curated by a catalog-wide Curator.

**Existing data requires no migration for the catalog-wide and per-group dedicated
groups.** They are already ordinary `AccessGroup` rows bound via ordinary
`GroupResourceBinding`s with ordinary `GroupMembership(role=Curator)` rows — the new
role+binding check finds them exactly as before, with no change to the underlying data,
only to how the check is performed and how the groups are surfaced in the UI (now visible
in the normal Collaborators panel, since nothing hides them, consistent with how they
already behave today).

**Existing "(Ungrouped)" dedicated groups are migrated**, since their scope no longer
exists: every member is promoted to catalog-wide Curator on that same catalog (reusing
the catalog-wide dedicated group if one already exists, by its existing historical name,
or creating one), so nobody's access silently regresses; the emptied "(Ungrouped)" group
and its binding are then deleted. See §7.

### 2. Curator UI consolidates into the same Collaborators panel — no bespoke modal

The Curation page (`CatalogCurationView`/`catalog-curation.html`) no longer builds or
renders its own curator-membership UI. Multiple panels may still coexist — a catalog-wide
one and one per `CatalogGroup` ("section") — but every one of them is the *same*
Collaborators panel already used on `catalog-detail.html`, with identical UI and
interaction, not a separately-built component. Concretely: the Curation page's
catalog-wide panel is the Catalog's own Collaborators panel; each section's panel is that
`CatalogGroup`'s own Collaborators panel (the same "Group Collaborators" modal already on
`catalog-detail.html`) — reusing the existing `catalog_access_group_*` /
`catalog_group_access_group_*` views and URLs. No new curator-specific add/remove views
or URLs are needed; `CatalogCuratorAddView`/`RemoveView`,
`CatalogGroupCuratorAddView`/`RemoveView`, `CatalogUngroupedCuratorAddView`/`RemoveView`,
and `partials/curator-scope.html` are deleted outright.

The "Ungrouped Items" section on the Curation page becomes a plain item list with no
membership panel of its own (§1) — curator assignment for ungrouped items happens only
via the catalog-wide panel.

**Visibility and action rules on the Curation page are unchanged.** A plain Admin still
sees every section for oversight with no edit action unless they separately hold Curator
there; a Curator (at whatever scope) still sees and can act only on the section(s) where
their role applies. This ADR changes only how roles are assigned and where that
assignment is managed — never who can see or act on what.

### 3. Each CatalogGroup's Collaborators panel shows which catalog-wide Curators also apply

Because Curator is exact-match (not level-based) and a `CatalogGroup`-scoped Curator
grant is independent of a catalog-wide one, an admin looking at one `CatalogGroup`'s
panel has no way to know who else — granted catalog-wide — can also curate this section,
without separately checking the Catalog's own panel. Every `CatalogGroup`'s Collaborators
panel therefore shows, read-only, which catalog-wide members hold the Curator role on the
parent Catalog, alongside its own (editable) direct bindings. This addendum is always
present on a `CatalogGroup`'s panel (not conditional on viewing it from the Curation
page specifically), since it's useful context regardless of which page the panel is
opened from, and keeps the computation in one place.

### 4. The Collaborators panel gets two explicit actions: "+ New Group" and "Attach Existing Group"

Replacing today's single "Add a Group" dropdown, the panel always offers both, side by
side:

- **"+ New Group"**: the admin types the group's own name themselves (never
  auto-generated, consistent with every other group in the system — see §1's removal of
  auto-naming). The group is created, the creator becomes its Admin member (same as the
  standalone create-group page today), and it is bound to the current resource in one
  step. Its (empty) membership can then be managed inline, without navigating away.
- **"Attach Existing Group"**: a `<select>` of groups the acting admin already belongs
  to — **unchanged in scope from today's behavior**
  (`AccessGroup.objects.filter(memberships__user=request.user)`); this is not widened to
  show every group in the system. The scope is enforced server-side, not just by the
  `<select>`'s contents: the attach views reject (with an inline panel error) any group
  the acting user is not a member of (`pipes.access.utils.user_is_group_member`;
  superusers bypass), so a guessed group id cannot be attached. Once attached, that
  group's full membership is shown
  **explicitly and immediately** on the resource's own page — no more guessing who's in
  a group you just attached.

### 5. Attached groups' membership is fully editable inline, gated on resource-admin

Every group shown on a Catalog/CatalogGroup's Collaborators panel — whether just created
via "+ New Group" or attached via "Attach Existing Group" — has its membership (add
member, remove member, change role) **fully editable right there**, not just visible.

This is gated on **resource-admin** (`user_has_role_on_object(user, resource,
min_level=5)` — the same check already used for binding/unbinding groups on that panel)
as a *baseline*, not requiring the group's own internal-admin status
(`user_level_in_group`) — but, per the tightening below, resource-admin on the one
resource in view is necessary, not sufficient, on its own. Today, editing a group's
membership from its own standalone page requires being Admin *within that specific
group*; this ADR adds an alternate path, parallel to ADR 0020 §2's precedent for the old
dedicated curator groups — a Catalog/CatalogGroup Admin can edit any group bound there
without needing separate standing inside that group, provided the tightened check below
is also satisfied. This avoids a confusing state where an admin can see a group's roster
on the resource page but can't act on it without first finding (or being refused)
separate access to the group's own page.

Because a group is one shared object, editing its membership from any resource it's
attached to is equivalent to editing it from any other resource it's attached to, or from
its own standalone page — there is no per-resource copy of a group's roster.

Because a roster edit changes access on **every** resource the group is bound to, being
resource-admin on the one resource in the URL is necessary but not sufficient. The acting
user must additionally be either group-internal Admin (`user_level_in_group >= 5`) or
resource-admin on every *other* resource the group is bound to
(`pipes.access.utils.user_is_admin_on_every_binding`; a `CatalogGroup` binding resolves to
its parent Catalog's admin, superusers bypass); otherwise the request is refused with 403.
Without this, an admin of their own catalog could attach a shared group and promote
themselves to Admin in it, escalating onto every unrelated resource (including
`Entity`/`ConfigRecord`) that group reaches.

**Removing a member, or changing a member's role away from Admin, must not silently leave
a bound resource with zero admins.** The check applies only when the membership being
edited is currently Admin-level and the edit takes it below Admin — the only kind of edit
that can remove coverage; edits to non-Admin memberships are never blocked (this keeps a
group bound only to a `CatalogGroup`, which has no own-admin coverage at all, editable).
Before applying such a change, every resource the
group is bound to (via `GroupResourceBinding`, not just the one the admin is currently
viewing) is checked for whether an Admin-level binding would still remain afterward,
across all of that resource's `UserResourceBinding`s and every `GroupMembership` reachable
through any `GroupResourceBinding` on it. If any bound resource would be left with zero
Admins, the edit is rejected with an error naming that resource. This generalizes the
existing `last_admin_check(resource, exclude_grb_pk=...)` (which only guards removing a
whole binding) to guard removing or demoting one specific membership inside a group that
stays bound.

### 6. Curator stays visible everywhere, including on Entity/ConfigRecord's group pages

Considered and rejected: hiding "Curator" from the role picker when a group is viewed in
an Entity/ConfigRecord context, since a Curator grant there has no effect (curation
checks only ever consult Catalog/CatalogGroup bindings, §1). Rejected because the only
role picker in the app lives on a group's own standalone page (`AccessGroupDetailView`),
which has no concept of "which resource type is this group currently bound to" — a group
can be bound to resources of several types at once, so there is no single context to
condition the picker on, and no resource-page role picker exists for Entity/ConfigRecord
to hide anything from in the first place (their "Collaborators" panel only ever offered
attach/detach, never a role choice — see §4, which adds role-editing only for
Catalog/CatalogGroup). Per prior explicit product direction, Curator remains visible and
selectable, unconditionally, everywhere a role can be chosen.

### 7. Deleting a blocked group lists every bound resource, with its role(s), as a link

`AccessGroupDeleteView`/`access-group-confirm-delete.html` stop reporting a bare count.
When a group can't be deleted because `GroupResourceBinding`s exist, the page lists every
bound resource as a clickable link to that resource's own page, alongside the role(s)
that group's members hold there — directly answering "can I safely remove this" without
guessing.

### 8. Data migration: promote, then clean up, the "(Ungrouped)" groups only

A one-time `RunPython` migration (following this app's established convention —
`pipes/catalog/migrations/0004_*.py`, `0005_*.py`) finds every `AccessGroup` whose name
matches the historical `"Curators of {catalog} (Ungrouped)"` pattern, bound to a
`Catalog` via `GroupResourceBinding`. For each, every member is granted Curator on that
same catalog's catalog-wide dedicated group (reusing one if it already exists by its
historical name, else creating one bound to the catalog) — then the now-empty
"(Ungrouped)" group and its binding are deleted. No other existing group, binding, or
membership is touched; the catalog-wide and per-`CatalogGroup` dedicated groups from
before this ADR require no migration at all (§1).

---

## Consequences

- `pipes/catalog/utils.py` loses the entire dedicated-curator-group mechanism (~150
  lines: all `_find_curator_group`/`_get_or_create_curator_group`/name-building/
  `find_*`/`get_or_create_*` functions, `curator_scope_context`,
  `user_can_curate_ungrouped`); gains a small, plain role+binding `user_can_curate`/
  `user_can_curate_group`/`user_can_curate_any_scope`.
- `CatalogCuratorAddView`, `CatalogCuratorRemoveView`, `CatalogGroupCuratorAddView`,
  `CatalogGroupCuratorRemoveView`, `CatalogUngroupedCuratorAddView`,
  `CatalogUngroupedCuratorRemoveView`, and `partials/curator-scope.html` are deleted,
  along with their 6 URL patterns.
- `CatalogCurationView` is simplified: no more per-section `curator_scope_context`
  building; sections reuse the Catalog's/CatalogGroup's existing Collaborators panel
  wiring; "Ungrouped Items" has no panel.
- `pipes/access/utils.py` gains: `create_and_attach_group(creator, resource, name,
  description)`; `add_group_member(group, user_id, role_id)`,
  `remove_group_member(group, user_id)`, `update_group_member_role(group, user_id,
  role_id)` (each returning an error string or `None`); a last-admin-safety check that
  generalizes `last_admin_check` to exclude one specific membership across every resource
  a group is bound to, not just one binding, and only fires when that membership is
  currently the thing supplying Admin coverage; `user_is_group_member(user, group)`
  (server-side enforcement of §4's "attach only your own groups") and
  `user_is_admin_on_every_binding(user, group, excluding_resource=None)` (server-side
  enforcement of §5's "admin everywhere the group reaches" rule, with superuser and
  group-internal-Admin bypasses, and `CatalogGroup` bindings resolved to their parent
  Catalog's admin).
- `partials/collaborators.html` becomes a dispatcher: callers that pass
  `create_url_name` (Catalog/CatalogGroup) render `partials/collaborators-unified.html` —
  "+ New Group" / "Attach Existing Group" as two explicit actions, inline full membership
  management for every listed group, and (on a `CatalogGroup`) the read-only
  catalog-wide-Curator addendum; every other caller (`Entity`/`ConfigRecord`) renders
  `partials/collaborators-simple.html`, the original attach/detach-only layout, unchanged.
- HTMX POST re-renders of a Catalog/CatalogGroup panel go through
  `pipes.catalog.utils.render_catalog_collaborators`/`render_catalog_group_collaborators`,
  which pass the same URL names as the GET views (and, for a `CatalogGroup`, the parent
  Catalog's `is_admin` via `render_collaborators_partial(is_admin_override=...)`), so error
  responses keep every control.
- `AccessGroupDeleteView`/`access-group-confirm-delete.html` list bound resources + roles
  instead of a count.
- `Entity`/`ConfigRecord` collaborator panels and the group role picker on
  `AccessGroupDetailView` are **untouched** — Curator remains visible and selectable
  there unconditionally, per §6.
- New migration `pipes/catalog/migrations/0006_promote_ungrouped_curators.py`.
- `sync_roles.py`'s `Curator` role description is updated to drop the
  "within catalogs they are explicitly assigned to curate [via a dedicated group]"
  framing tied to the removed mechanism.
- ADR 0003 §"Access Groups UI", ADR 0012 §1/§6, and ADR 0020 §1/§2/§2b/§5/§6 are amended
  to describe the system this ADR produces; ADR 0020's role-renumbering decision
  (Curator=level 4, Admin=level 5 app-wide) is **unaffected** and is not revisited here.
- **Noticed, not touched:** `CatalogGroupAccessGroupRevokeView` does not call
  `last_admin_check` before revoking a binding, unlike the Catalog-level revoke view —
  this predates this ADR and is out of its scope (a `CatalogGroup`'s own `is_admin`
  status is already inherited display-only from its parent Catalog per
  `CatalogDetailView`, not gated by its own bindings, so the asymmetry may well be
  intentional); flagged here rather than silently perpetuated or silently changed.
- **Deferred:** extending this unified panel design to `Entity`/`ConfigRecord` is not
  precluded by this ADR but is not done here.
