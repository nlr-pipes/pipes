# ADR 0022 — Inline Per-Section Access Area on the Catalog Manage Page, and the Ungrouped Binding Scope

**Date:** 2026-11-01
**Updated:** 2026-11-01, 2026-11-02, 2026-11-09, 2026-11-10, 2026-11-22, 2026-11-23 (×2), 2026-11-24, 2026-11-30, 2026-12-09
**Status:** Accepted

---

## Context

The per-catalog Manage page (`/catalogs/<pk>/manage/`, `CatalogDetailView`/`catalog-detail.html`,
ADR 0020 §5 as amended by ADR 0021 §2) shows one section per `CatalogGroup` plus a
trailing "Ungrouped Items" section. Each `CatalogGroup` section's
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

### 1. The per-section Collaborators panel moves inline — no modal around the roster

Each `CatalogGroup` section, and the Ungrouped section, renders its access area directly
in the section's own markup — in place, top to bottom — instead of behind a "Manage
Collaborators" button and modal. `partials/curation-section-access.html` is the new
partial that renders this shape: an "Access Groups" heading, then either an empty-state
callout or one card per bound group, each card showing the group's name, an Admin-only
"Detach group" action (unbinds the `GroupResourceBinding`, does not delete the
`AccessGroup` itself), gated behind a centered Bootstrap confirm modal (one per section,
`#detachGroupModal-<modal_key>`, styled like the page's Delete Catalog modal) that names
the clicked group. The group's own hidden HTMX form (`#detach-form-<modal_key>-<group_pk>`)
lives inside the swapped panel; the button carries `data-detach-form` and `data-group-name`,
a `show.bs.modal` listener fills the modal from them, and the modal's "Detach" button submits
that form. The modal is rendered for every Admin whatever the bindings, so a group attached
or created after page load, whose panel arrives through an `hx-select` swap that discards
everything outside `#section-access-<modal_key>`, can be detached without a reload. Each card also shows that group's
full membership roster inline via `partials/group-membership-panel.html` (the same
sub-partial already used inside the modal-based panel — email / name / organization / role picker /
remove, plus the "Add member" control (a plain email input; typeahead search only for a superuser), rendered with no surrounding
modal). The catalog-wide Collaborators area (§1a below) renders inside the Manage page's
Catalog Info card, not inside each `CatalogGroup` section.

Each access area sits behind a one-line, in-place disclosure bar
(`pipes/catalog/templates/partials/manage-access-bar.html`) at the bottom of its section,
titled "Catalog-level Collaborators", "Group-level Access" or "Ungrouped-level Access":
the bar names the bound access groups, or states in amber that none is attached, and opens
to the full roster on click. Every bar starts collapsed on page load. The roster stays in the
page's DOM inside the bar (no modal, no extra request), and the bar re-reads the group names
after each HTMX swap inside it, so attaching or detaching a group updates the summary
without a reload.

The bar and the partials under it are included with `only`, so each include hop passes
`csrf_token=csrf_token` explicitly (the three `manage-access-bar.html` includes in
`catalog-detail.html`, and the `curation-section-access.html` include inside the bar).
Every `hx-post` form in the access area (attach, create & attach, member add / remove / role,
invitations, detach) therefore renders its `{% csrf_token %}`. Without it production, where
`CSRF_COOKIE_HTTPONLY` hides the cookie from `base.js`, answers each of these POSTs with 403
before the view runs. `pipes/catalog/tests/test_catalog_manage_csrf.py` posts the token
scraped from the rendered Manage page with CSRF checks enforced.

**Creating a new group or attaching an existing one still opens a small modal**, scoped to
just that one action, keyed per section (`modal_key`: `catalog-wide`, or a
`CatalogGroup`/`CatalogUngroupedScope`'s own identifying key) — triggered by "Create New
Group" / "Attach Existing Group" buttons below the roster card(s). This keeps the
always-visible roster fully inline (the goal this ADR set out to achieve — no click needed
to see who curates a section) while the less-frequent creation/attachment actions stay in
a focused modal rather than crowding the section with two inline forms at all times. Each
of these two forms is an HTMX POST that swaps the whole access area (including itself,
re-rendered) and closes the modal via a `collaboratorGranted` listener bound once at the
document level (the swapped panel is a sibling of its own modals in the DOM, not a
descendant, so the listener must be attached at the document level to reliably catch the
bubbled event). A validation error (e.g. "Please enter a group name") re-renders inside the
*same still-open* modal via an out-of-band swap, driven by a `_modal_source` hidden field
each form carries and `render_collaborators_partial`'s `modal_source` context key — not
inside the swapped access area where the user wouldn't see it (the modal stays open on
error, no page-reload listener needed either way).

Every per-member add/remove/role-update form inside the inline roster still targets
`hx-target="closest .collaborators-panel" hx-swap="outerHTML"`, exactly as the modal-based
panel did.

**The catalog-wide Collaborators area (inside Catalog Info) uses this same inline shape** —
it keeps the title "Collaborators" and the explanatory copy, but, like
a `CatalogGroup` section, includes `partials/curation-section-access.html` directly
(`modal_key="catalog-wide"`) rather than opening the old `#catalogAccessModal` behind a
"Manage" button; that modal and its reload-on-close JS are removed from
`catalog-detail.html` entirely. A non-admin viewer sees the same card with its mutation
controls hidden, not a separate roster (§1a).

Because `partials/collaborators.html`, `partials/collaborators-unified.html`, and
`partials/collaborators-simple.html` (the modal-shaped panels `Entity`/`ConfigRecord`
pages still use) are unchanged, the existing
`CatalogAccessGroup*`/`CatalogCollaborator*`/`CatalogGroupAccessGroup*`/`CatalogGroupCollaborator*`
views serve two different rendered shapes from the same underlying mutation logic: a
hidden `_render=inline` field, present only on forms inside
`partials/curation-section-access.html`, tells each of these views to pass
`template_name='partials/curation-section-access.html'` to
`render_catalog_collaborators()`/`render_catalog_group_collaborators()` instead of leaving
it at its default (`partials/collaborators.html`'s modal shape); `render_catalog_collaborators()`
(the catalog-wide helper) gains the same `template_name` passthrough for this reason, used
by the catalog-wide `CatalogAccessGroupAddView`/`RevokeView`/`CatalogCollaboratorCreateView`/
`CatalogCollaboratorMemberView` exactly as the `CatalogGroup` views already used it.
`partials/group-membership-panel.html` gains a `render_mode` parameter for the same
reason: included with `render_mode="inline"` from the new partial, it threads its own
`_render=inline` hidden field into its per-member add/remove/role-update forms and targets
the inline access area rather than the modal's panel container in that mode, so a roster
edit started from the inline area re-renders back into the inline shape rather than the
modal's. `catalog-detail.html` (the Manage page) now renders every one of its access
areas — catalog-wide, per-group, and ungrouped — in this inline shape; it has no
modal-based Collaborators panel of its own.

#### 1a. Every viewer sees the same catalog-wide Collaborators card, mutation controls admin-gated

There is no separate "Catalog-wide Curators" roster. Admins and plain viewers of the
Manage page see the same catalog-wide Collaborators area (a scoped Curator sees only their
own sections' access bars), built from the same `collaborators_context()`/`partials/curation-section-access.html`
shape as any `CatalogGroup` section — the full roster of every group bound to the Catalog
is always visible; only the "Detach group," "Create New Group," "Attach Existing Group,"
and per-member add/remove/role controls are hidden for a non-admin viewer (the same
`is_admin` gate `group-membership-panel.html` and `curation-section-access.html` already
apply everywhere else).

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

`CatalogDetailView` builds a section's `access` dict whenever `is_admin or can_curate` is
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
Viewing the Manage page (`CatalogDetailView.get()`) never creates one: when no row
exists yet, an unsaved, in-memory `CatalogUngroupedScope(catalog=catalog)` instance
(`pk=None`) is passed to `collaborators_context()` so the inline area still renders — its
empty-state "+ Access Group" callout — without ever writing to the database on a GET. The
section's `access` key is present under the same `is_admin or ungrouped_can_curate`
condition as any other section, whether or not a row has been persisted; "no scope row"
and "an existing scope row with no bindings" render identically.

`user_can_curate_ungrouped(user, catalog)` is the Ungrouped counterpart to
`user_can_curate_group`: a Curator or Admin role, through a group bound via
`GroupResourceBinding` or a direct `UserResourceBinding`, on this catalog's
`CatalogUngroupedScope` row. If no
such row exists, nobody is scoped-Ungrouped curator — there is nothing bound yet.
`user_can_curate_any_scope` ORs this in as a third alternative alongside catalog-wide and
per-`CatalogGroup`. `user_can_curate_item` includes the matching branch: an item with no group is curatable by a
catalog-wide Curator or Admin **or** an Ungrouped-scope Curator or Admin.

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
to `catalog_detail` (the parent catalog's Manage page) — the same target as the
`CatalogGroup` branch, since the Ungrouped section's only UI surface is that same Manage
page. `AccessRoleListView._build_catalog_roles` recognizes a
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

### 6. A section-scoped curator sees their own section's in-progress items

Per-section item visibility on the Manage page and Browse is specified in ADR 0029 §8–§10. A
curator scoped to one `CatalogGroup` (or the ungrouped scope) sees that section's pending content
and archived items, and sees other sections' in-progress items as status only. Admins see every
section for oversight. Per-section curate gating uses `user_can_curate_group` /
`user_can_curate_ungrouped` and, per item, `user_can_curate_item`.

### 7. Item pages admit a Curator

`CatalogItemDetailView` admits an item's Curators (via `user_can_curate_item`) and catalog Admins to
the pending content of an in-progress item (ADR 0029 §8). `ctx['is_admin']` stays a strict
`role.level >= 5` check, so a Curator sees no Admin-only controls.

---

## Consequences

- New model `CatalogUngroupedScope` (created by catalog migration `0003_per_catalog_items`), a plain
  `OneToOneField` to `Catalog` with no other fields, created lazily via `get_or_create`
  from the four new access views only — never from `CatalogDetailView.get()`.
- New permission check `pipes.catalog.helpers.utils.user_can_curate_ungrouped`; `user_can_curate_any_scope`
  gains it as a third OR branch; `user_can_curate_item` includes the matching ungrouped
  branch for an item with no group.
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
  `CatalogUngroupedScope` branch resolving to `catalog_detail`, the same target as the
  `CatalogGroup` branch.
- `pipes/access/views/AccessRoleListView.py`'s `_build_catalog_roles` gains a parallel
  `CatalogUngroupedScope` branch alongside its existing `CatalogGroup` handling, resolving
  each scope row back to its `catalog` FK and rendering with `catalog_group=None`.
- `CatalogDetailView`: a `CatalogGroup` section's `access` key is built whenever
  `is_admin or can_curate`, not only `is_admin`; the "Ungrouped Items" section gets its
  own `access` key under the equivalent `is_admin or ungrouped_can_curate` condition,
  built from either the catalog's persisted `CatalogUngroupedScope` row or, when none
  exists, an unsaved in-memory instance — so a GET never writes to the database regardless
  of whether the section has ever had a group attached.
- New partial `pipes/access/templates/partials/curation-section-access.html` — the inline
  roster with small per-action create/attach modals (§1), taking the same context shape
  `collaborators_context()` already produces plus a `modal_key` to namespace those modals
  per section. `partials/group-membership-panel.html` gains a `render_mode` parameter so
  its per-member forms carry a `_render=inline` marker and target `.access-area` (not
  `.collaborators-panel`) only when included from this new partial. The
  `CatalogAccessGroup*`/`CatalogCollaborator*`/`CatalogGroupAccessGroup*`/`CatalogGroupCollaborator*`
  views (catalog-wide and per-group alike) detect that same `_render=inline` POST marker
  and pass `template_name='partials/curation-section-access.html'` to
  `render_catalog_collaborators()`/`render_catalog_group_collaborators()` when present, so
  the one set of views correctly serves both `catalog-detail.html`'s unchanged modal and
  this page's inline sections; `render_catalog_collaborators()`/`render_collaborators_partial()`
  gain a `modal_source` context key (from the POST's `_modal_source` field) so a validation
  error renders back inside whichever of the two per-action modals triggered it.
- `catalog-detail.html` (the Manage page) renders no per-section "Manage Collaborators"
  button or modal; each section, including the catalog-wide one, includes
  `curation-section-access.html` directly, with mutation controls admin-gated and the
  roster itself always visible to any viewer who reaches that section (§1a).
- `CatalogDetailView` and `CatalogBrowseView` (§6) resolve item visibility per section under
  ADR 0029 §8: a section-scoped curator sees their own section's pending content, and other
  sections' in-progress items as status only.
- `CatalogItemDetailView` (§7) admits an item's Curators (`user_can_curate_item`) and catalog
  Admins to pending content; `is_admin` context remains a strict Admin-only check.
- ADR 0020 §2b/§6 and ADR 0021 §1/§2's statements that the ungrouped scope is permanently
  dropped describe their own time accurately and are not edited; this ADR is the current,
  authoritative record of the scope's (re)existence and shape.
