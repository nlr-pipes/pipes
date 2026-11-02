# ADR 0022 — Inline Per-Section Access Area on the Curation Page, and the Ungrouped Binding Scope

**Date:** 2026-11-01
**Updated:** 2026-11-01
**Status:** Accepted

---

## Context

The per-catalog Curation page (`/catalogs/<pk>/curation/`, `CatalogCurationView` /
`catalog-curation.html`, ADR 0020 §5 as amended by ADR 0021 §2) shows one section per
`CatalogGroup` plus a trailing "Ungrouped Items" section. Each `CatalogGroup` section's
collaborator/curator management lives behind a "Manage Collaborators" button that opens a
Bootstrap modal containing the shared Collaborators panel (`partials/collaborators.html` →
`partials/collaborators-unified.html`). Users working this page in practice find the modal
indirection unnecessary friction: who curates a section, and the single group that grants
it, should be visible and editable directly in the section, with no extra click or
overlay.

Separately, the "Ungrouped Items" section has no access area at all. ADR 0021 §1
deliberately dropped the distinct "ungrouped" curator scope that ADR 0020 §2b had
introduced, because under that design the only way to represent "the ungrouped bucket" was
a second group bound to the `Catalog` itself, disambiguated from the catalog-wide group
purely by a hardcoded name (`"Curators of {catalog} (Ungrouped)"`) — a mechanism ADR 0021
replaced everywhere else with an ordinary role+binding check that has no use for name
matching. Once name disambiguation was gone, there was no remaining resource for an
ungrouped-items group to bind to that wasn't already the catalog-wide binding, so ADR 0021
removed the scope rather than invent a placeholder object with no other justification.

This page's redesign gives that placeholder a real reason to exist: an inline access area
needs a concrete bindable resource to render a "+ Access Group" control against for the
Ungrouped section, exactly as the CatalogGroup sections already have `CatalogGroup` itself
to bind against. This ADR reintroduces the ungrouped scope for that purpose.

---

## Decision

### 1. The per-section Collaborators panel moves inline — no modal

Each `CatalogGroup` section, and the Ungrouped section, renders its access area directly
in the section's own markup — in place, top to bottom — instead of behind a "Manage
Collaborators" button and modal. `partials/curation-section-access.html` is the new
partial that renders this shape: an empty-state callout ("No access group attached") when
the section has no bound group yet, or one card per bound group when it does, each card
showing the group's name, an Admin-only "Remove group" button, and that group's full
membership roster via `partials/group-membership-panel.html` (the same sub-partial already
used inside the modal-based panel — email / name / role picker / remove, plus the
search-by-email "Add member" control). A read-only "Catalog-wide Curators" list (tagged
`[Catalog-wide]`) is shown beneath a `CatalogGroup` section's own group(s), exactly as it
was in the modal (`collaborators_context`'s `catalog_wide_curators` key, unchanged).

Every add/revoke/create/member-edit form inside the inline area still targets
`hx-target="closest .collaborators-panel" hx-swap="outerHTML"`, exactly as the modal-based
panel did — the swap itself is the visible update, in place in the page, with no modal to
close and no page-reload listener needed.

**The catalog-wide Collaborators card (right column) is unchanged.** It keeps its existing
"Manage" button and `#catalogAccessModal` modal exactly as before — this redesign is
scoped to the per-section areas only.

Because `partials/collaborators.html`, `partials/collaborators-unified.html`, and
`partials/collaborators-simple.html` (the modal-shaped panels `catalog-detail.html` and
`Entity`/`ConfigRecord` pages still use) are unchanged, the four existing
`CatalogGroupAccessGroup*`/`CatalogGroupCollaborator*` views now serve two different
rendered shapes from the same underlying mutation logic: a hidden `_render=inline` field,
present only on forms inside `partials/curation-section-access.html`, tells each of these
views to pass `template_name='partials/curation-section-access.html'` to
`render_catalog_group_collaborators()` instead of leaving it at its default
(`partials/collaborators.html`'s modal shape). `partials/group-membership-panel.html`
gains a `render_mode` parameter for the same reason: included with `render_mode="inline"`
from the new partial, it threads its own `_render=inline` hidden field into its per-member
add/remove/role-update forms, so a roster edit started from the inline area re-renders
back into the inline shape rather than the modal's; `catalog-detail.html`'s modal call
site omits `render_mode` entirely and keeps rendering its forms exactly as before.

### 2. One explicit group per section, by default — full multi-group capability retained

The inline area is designed around a section normally having **one** bound access group:
an empty section shows a single "+ Access Group" (or, once one exists, "+ Attach Another
Group") action, not a crowded multi-group management surface. Nothing in the underlying
data model changes to enforce this as a hard limit — a `GroupResourceBinding` is still a
plain many-to-many edge, so a section with more than one bound group (today reachable only
by direct action, e.g. attaching a second group from this same inline control, or any other
code path that writes a `GroupResourceBinding`) renders one card per group, stacked, each
fully editable. The one-group default is a UI convention for the common case, not a
constraint the page enforces.

### 3. Non-admin, scope-matching curators see their section's access area read-only

`CatalogCurationView` builds a section's `access` dict whenever `is_admin or can_curate` is
true for that section — not only for `is_admin`, as before. A non-admin curator scoped
exactly to that section (a `CatalogGroup` Curator, or — per §4 below — an Ungrouped-scope
Curator) therefore sees the same inline area: the bound group's name and full roster, so
they can see who else curates alongside them, with every mutating control
(Remove group, role `<select>`, member add/remove) hidden by the same `is_admin` gate
`group-membership-panel.html` and `curation-section-access.html` already apply. This
widens *who gets a non-`None` `access` dict to render from*; it does not change *who can
act on it* — `collaborators_context`'s own `is_admin` key still reflects strictly whether
this viewer is Catalog Admin, independent of why the dict was built. A catalog-wide
Curator who is not also Admin sees sections the same way, since catalog-wide curation is a
strict superset of any single section's scope.

### 4. The Ungrouped scope comes back — `CatalogUngroupedScope`, bound explicitly, not by name

A new model, `CatalogUngroupedScope`, is a trivial one-row-per-`Catalog` table whose only
purpose is to exist as a `GroupResourceBinding` target — the same role `CatalogGroup`
already plays for being bindable with no admin concept of its own:

```python
class CatalogUngroupedScope(models.Model):
    catalog = models.OneToOneField(Catalog, on_delete=models.CASCADE, related_name='ungrouped_scope')

    class Meta:
        verbose_name = 'Catalog Ungrouped Scope'
        verbose_name_plural = 'Catalog Ungrouped Scopes'
        db_table = 'pipes_catalog_ungrouped_scopes'
```

A row is created lazily, via `get_or_create`, the first time an admin action actually
attaches, creates, or edits a group against the Ungrouped section — never eagerly.
Viewing the Curation page (`CatalogCurationView.get()`) never creates one: when no row
exists yet, an unsaved, in-memory `CatalogUngroupedScope(catalog=catalog)` instance
(`pk=None`) is passed to `collaborators_context()` so the inline area still renders — its
empty-state "+ Access Group" callout — without ever writing to the database on a GET. The
section's `access` key is present under the same `is_admin or ungrouped_can_curate`
condition as any other section, whether or not a row has been persisted; "no scope row"
and "an existing scope row with no bindings" render identically.

`user_can_curate_ungrouped(user, catalog)` is the Ungrouped counterpart to
`user_can_curate_group`: an exact-match `GroupMembership(role__name='Curator')` in a group
bound, via `GroupResourceBinding`, to this catalog's `CatalogUngroupedScope` row. If no
such row exists, nobody is scoped-Ungrouped curator — there is nothing bound yet.
`user_can_curate_any_scope` ORs this in as a third alternative alongside catalog-wide and
per-`CatalogGroup`. `CatalogItemCurateView._can_curate_item` gains the matching branch
back: an item that belongs to no `CatalogGroup` within this catalog is curatable by a
catalog-wide Curator **or** an Ungrouped-scope Curator (previously catalog-wide only).

Four views, siblings of the existing `CatalogGroupAccessGroupAddView`/`RevokeView` +
`CatalogGroupCollaboratorCreateView`/`MemberView` pattern, manage this scope's bindings,
all gated on `user_has_role_on_object(user, catalog, min_level=5)` (there is no parent
to inherit admin from other than the `Catalog` itself):

| View | URL | URL name |
|------|-----|----------|
| `CatalogUngroupedAccessGroupAddView` | `POST /catalogs/<pk>/ungrouped/access/add/` | `catalog_ungrouped_access_group_add` |
| `CatalogUngroupedAccessGroupRevokeView` | `POST /catalogs/<pk>/ungrouped/access/<gid>/revoke/` | `catalog_ungrouped_access_group_revoke` |
| `CatalogUngroupedCollaboratorCreateView` | `POST /catalogs/<pk>/ungrouped/access/create/` | `catalog_ungrouped_access_group_create` |
| `CatalogUngroupedCollaboratorMemberView` | `POST /catalogs/<pk>/ungrouped/access/<gid>/members/add/`, `.../members/<uid>/remove/`, `.../members/<uid>/role/` | `catalog_ungrouped_access_group_member_add` / `catalog_ungrouped_access_group_member_remove` / `catalog_ungrouped_access_group_member_role_update` |

Unlike the `CatalogGroup` scheme (`<pk>` for the catalog, `<cgid>` for the group), there is
exactly one `CatalogUngroupedScope` per catalog, so its URLs carry only the catalog's own
`pk` — no second path segment identifies "which ungrouped scope." `collaborators_context()`
(and `render_collaborators_partial()`, which forwards it) therefore gains a
`url_pk_override` parameter: when given, it replaces `resource.pk` as the final path
segment in every URL the function builds, while `GroupResourceBinding` queries still run
against the actual `resource` (the scope row, keyed by its own `pk`, not the catalog's).
`render_catalog_ungrouped_collaborators()` passes `url_pk_override=catalog.pk` for exactly
this reason. `CatalogUngroupedCollaboratorMemberView` re-validates that a given `gid` is
actually bound to this specific scope (not merely guessable) before allowing any
membership change, the same discipline `CatalogGroupCollaboratorMemberView` already
applies — and, like it, requires `user_is_admin_on_every_binding` (gaining a sibling branch
resolving a `CatalogUngroupedScope` binding to its parent `Catalog`'s admin, alongside the
existing `CatalogGroup` branch), since editing a shared group's roster from this scope
affects every other resource that group reaches too.

`AccessGroupDeleteView._resource_url` gains a `CatalogUngroupedScope` branch linking back
to `catalog_curation` (the parent catalog's Curation page) — deliberately *not*
`catalog_detail`, unlike the `CatalogGroup` branch, since the Ungrouped scope has no
representation anywhere on the catalog's admin-management page; its only UI surface is the
Curation page. `AccessRoleListView._build_catalog_roles` recognizes a
`CatalogUngroupedScope` binding the same way it already recognizes a `CatalogGroup`
binding — contributing to catalog visibility, to the per-user membership-role lookup, and
to the flat per-catalog row list, rendered with `catalog_group=None` exactly like a direct
catalog-level binding row (there is no separate "Ungrouped" column; the row is
distinguishable only by which `GroupResourceBinding` produced it) — so a user whose only
grant anywhere is via the Ungrouped section's access group still appears on the
access-roles page.

### 5. Relationship to ADR 0021 — a partial, deliberate reversal

This is a **partial** reversal of ADR 0021 §1/§2, not a rejection of its reasoning. ADR
0021 was correct that the *old* ungrouped mechanism — a second group bound to the same
`(Catalog, catalog.pk)` target as the catalog-wide group, disambiguated only by a
hardcoded name string — was unmaintainable: nothing enforced the naming convention, the
lookup had to filter on name to avoid colliding with the catalog-wide group, and the whole
scheme was invisible in the ordinary Collaborators UI. None of that returns here.

What changes is that this ADR gives the Ungrouped scope its own real, distinct bindable
resource (`CatalogUngroupedScope`), so a `GroupResourceBinding` naturally and
unambiguously targets "the Ungrouped scope of this catalog" without needing a name to
disambiguate it from "this catalog as a whole." Every other decision ADR 0021 made
continues to apply to this scope exactly as it applies to `CatalogGroup`: Curator is a
plain role, resolved by `role+binding`, never by name (§1); there is no auto-provisioned
or specially-named group — every group bound to the Ungrouped scope is an ordinary
`AccessGroup` the admin explicitly created or attached, through the same "+ New Group" /
"Attach Existing Group" actions (§4); editing a bound group's roster from this scope is
gated on resource-admin plus `user_is_admin_on_every_binding` (§5); an edit that would
leave some other resource the group reaches with zero Admins is rejected by the same
last-admin check (§5). The Ungrouped scope is, in other words, now a third peer of
`Catalog` and `CatalogGroup` in every mechanism ADR 0021 built — not a special case bolted
back on with the old name-matching approach.

---

## Consequences

- New model `CatalogUngroupedScope` (migration `0007_catalogungroupedscope.py`), a plain
  `OneToOneField` to `Catalog` with no other fields, created lazily via `get_or_create`
  from the four new access views only — never from `CatalogCurationView.get()`.
- New permission check `pipes.catalog.utils.user_can_curate_ungrouped`; `user_can_curate_any_scope`
  gains it as a third OR branch; `CatalogItemCurateView._can_curate_item` gains the matching
  ungrouped branch back for an item in no `CatalogGroup`.
- New views `CatalogUngroupedAccessGroupAddView`, `CatalogUngroupedAccessGroupRevokeView`,
  `CatalogUngroupedCollaboratorCreateView`, `CatalogUngroupedCollaboratorMemberView`, and
  their 6 URL patterns (`catalog_ungrouped_access_group_add`,
  `catalog_ungrouped_access_group_revoke`, `catalog_ungrouped_access_group_create`,
  `catalog_ungrouped_access_group_member_add`,
  `catalog_ungrouped_access_group_member_remove`,
  `catalog_ungrouped_access_group_member_role_update`); a new helper
  `pipes.catalog.utils.render_catalog_ungrouped_collaborators`.
- `pipes/access/utils.py`: `collaborators_context()`/`render_collaborators_partial()` gain
  `url_pk_override`, used only by the Ungrouped scope's single-path-segment URL scheme;
  `user_is_admin_on_every_binding` gains a `CatalogUngroupedScope` → parent-`Catalog`
  resolution branch alongside the existing `CatalogGroup` branch.
- `pipes/access/views/AccessGroupDeleteView.py`'s `_resource_url` gains a
  `CatalogUngroupedScope` branch resolving to `catalog_curation` (not `catalog_detail`).
- `pipes/access/views/AccessRoleListView.py`'s `_build_catalog_roles` gains a parallel
  `CatalogUngroupedScope` branch alongside its existing `CatalogGroup` handling, resolving
  each scope row back to its `catalog` FK and rendering with `catalog_group=None`.
- `CatalogCurationView`: a `CatalogGroup` section's `access` key is now built whenever
  `is_admin or can_curate`, not only `is_admin`; the "Ungrouped Items" section gains its
  own `access` key under the equivalent `is_admin or ungrouped_can_curate` condition,
  built from either the catalog's persisted `CatalogUngroupedScope` row or, when none
  exists, an unsaved in-memory instance — so a GET never writes to the database regardless
  of whether the section has ever had a group attached.
- New partial `pipes/access/templates/partials/curation-section-access.html` — the inline,
  no-modal access area, taking the same context shape `collaborators_context()` already
  produces. `partials/group-membership-panel.html` gains a `render_mode` parameter so its
  per-member forms carry a `_render=inline` marker only when included from this new
  partial. The four `CatalogGroupAccessGroup*`/`CatalogGroupCollaborator*` views detect
  that same `_render=inline` POST marker and pass
  `template_name='partials/curation-section-access.html'` to
  `render_catalog_group_collaborators()` when present, so the one set of views correctly
  serves both `catalog-detail.html`'s unchanged modal and this page's inline sections.
- `catalog-curation.html` no longer renders a per-section "Manage Collaborators" button or
  modal; each section includes `curation-section-access.html` directly. The catalog-wide
  `#catalogAccessModal` (right column) is unchanged.
- ADR 0020 §2b/§6 and ADR 0021 §1/§2's statements that the ungrouped scope is permanently
  dropped describe their own time accurately and are not edited; this ADR is the current,
  authoritative record of the scope's (re)existence and shape.
