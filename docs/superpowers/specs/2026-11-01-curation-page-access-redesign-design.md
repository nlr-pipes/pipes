# Curation Page Access Redesign — Design

**Scope:** `/catalogs/<pk>/curation/` only (`catalog-curation.html` + `CatalogCurationView`).
No other page's markup, views, or URLs change as part of this work, except where a new
binding scope (ungrouped) requires new views/URLs that only this page links to.

## Why

On the Curation page today, each section (a `CatalogGroup`, or the trailing "Ungrouped
Items" section) exposes collaborator/curator management through a "Manage Collaborators"
button that opens a Bootstrap modal containing the shared `partials/collaborators.html`
panel. The user finds this implicit and wants it redesigned: the access group attached to
a section, and who curates there, should be visible and editable directly in the section,
with no modal.

## What's changing

### 1. No modal — inline access area per section

Each section card (items table + access area) renders in place, top to bottom, no modal,
no "Manage Collaborators" button. This replaces the `data-bs-toggle="modal"` button and
the `<div class="modal" id="sectionAccessModal-...">` block currently in
`catalog-curation.html` — one per `CatalogGroup`/Ungrouped section.

**The catalog-wide `#catalogAccessModal` (right column) is explicitly untouched** — it
keeps its existing "Manage" button + modal exactly as today. The user asked to redesign
"the group section, and ungrouped section" only; the catalog-wide collaborators card was
never in scope, and "no modal" in this document refers only to the per-section modals
being replaced. (Builder-check flagged this as a contradiction between §1 and §5 in an
earlier draft — resolved here: only the per-section modals are removed.)

**HTMX re-render contract for the new inline cards:** today's modal flow re-renders
`partials/collaborators.html` via `hx-target="closest .collaborators-panel"` and relies
on a `hidden.bs.modal` listener to reload the page on close. With no modal, each
section's access area becomes its own `.collaborators-panel`-rooted fragment directly in
the page (not inside a modal body), and every add/revoke/create/member form in that
section targets `hx-target="closest .collaborators-panel" hx-swap="outerHTML"` exactly as
today — the swap itself is the visible update, so no page reload or modal-close listener
is needed at all. Write a new partial, `partials/curation-section-access.html`, that
takes the same inputs `collaborators_context()` already produces
(`group_bindings`/`collab_create_url`/`collab_add_url`/`user_groups`/`roles`/`is_admin`/
`catalog_wide_curators`) and renders: the empty-state "+ Access Group" callout when
`group_bindings` is empty, else one card per binding (name, "Remove group" button wired
to `binding.revoke_url`, then `{% include "partials/group-membership-panel.html" with
group=binding.group members=binding.members roles=roles
member_add_url=binding.member_add_url is_admin=is_admin %}` exactly as
`collaborators-unified.html` already does), followed by a "+ Attach another group" form
using `collab_add_url`/`user_groups` (the existing `<select>` of the admin's own groups),
and a "+ New Group" form using `collab_create_url` — both admin-gated, both rendered
inline (no modal) directly under the card(s), not hidden behind the existing "+ New
Group"/"Attach Existing Group" side-by-side layout from `collaborators-unified.html`
(this page simplifies that to one stacked flow, consistent with the one-group-per-section
default in §2). `catalog-curation.html` includes this partial once per section (CatalogGroup
or Ungrouped), passing that section's own `access` dict, wrapped in a `<div
class="collaborators-panel">` root so the `hx-target="closest .collaborators-panel"`
resolution on each inner form still works unchanged.

### 2. One explicit access group per section (not a multi-group roster)

Where today's shared Collaborators panel is built around a resource having arbitrarily
many bound `AccessGroup`s, this page's redesigned section instead primarily shows **one**
explicit access group:

- If a section (CatalogGroup or Ungrouped) has **no** group bound to it yet: show a
  dashed empty-state callout with a **"+ Access Group"** button (Admin-only).
- If a section has **one or more** groups bound (today's data model allows multiple;
  nothing in this change removes that possibility, e.g. via direct DB/API manipulation or
  a future change elsewhere): render each as its own card, in the same shape, stacked. A
  **"+ Attach another group"** ghost button stays available below the card(s) so an admin
  isn't blocked from adding a second group deliberately — but there is no implicit
  creation anywhere: every group shown was explicitly created or attached by an admin
  action on this page (or on another page's collaborators panel, since it's the same
  underlying `GroupResourceBinding`).

Each group's card shows:
- The group's name.
- **"Remove group"** (Admin-only) — unbinds the `GroupResourceBinding` entirely (not a
  Curator-only revoke). If removing would leave some *other* resource the group is bound
  to with zero Admins, the existing `last_admin_check`-style guard applies exactly as it
  does today; this card only touches the binding to *this* section's resource, so that
  guard's existing semantics (checked against the resource being unbound) carry over
  unchanged.
- The group's **full membership roster** (not a curators-only filtered list) — reusing
  `partials/group-membership-panel.html` exactly as already used inside
  `collaborators-unified.html` today: email / name / role dropdown / remove, plus the
  "search by email → pick role → Add" control. This is the same roster UI already shown
  in the modal today, just promoted out of the modal into the section's own markup. Any
  role can be assigned here, same as the existing panel — this page does not narrow the
  picker to Curator-only, consistent with ADR 0021 §6 (Curator stays a normal, visible
  role everywhere).
- A read-only **catalog-wide curators** note (existing `catalog_wide_curators` context key
  from `collaborators_context`), shown only for a `CatalogGroup` section, exactly as today.

Non-admin curators (someone who can curate this section but isn't Catalog Admin) see the
items table and, read-only, the group's name and roster (so they can see who else
curates here) — no Remove/Add/role-edit controls and no "+ Access Group" / "+ Attach
another group" buttons. Mutating controls stay gated by `is_admin` exactly as today
(`collaborators_context`/`group-membership-panel.html` already gate every mutating
control on that flag) — no new gating concept is introduced.

**This requires a behavior change in `CatalogCurationView.get()`.** Today, `section['access']`
is populated only `if is_admin:` — a non-admin curator never gets an `access` dict at all,
so there would be nothing for the read-only view to render. Change the condition on each
section (CatalogGroup and, per §3/§4, Ungrouped once it has a scope row) to `if is_admin or
can_curate:`, and pass `collaborators_context`'s own `is_admin` key through unchanged
(it already reflects whether *this specific viewer* is Catalog Admin, independent of why
`access` got built) so the template's existing `{% if is_admin %}` guards inside
`group-membership-panel.html` keep hiding mutating controls from a can-curate-but-not-admin
viewer automatically — no new gating concept, just widening who gets a non-`None` `access`
dict to build the read-only view from.

### 3. Ungrouped section gets a real binding scope (reverses ADR 0021 §1 in part)

ADR 0021 deliberately removed the "ungrouped" curator scope because there was no real
resource to bind a group to, and a sentinel object wasn't justified at the time. This
redesign reintroduces that scope because the new UI needs a concrete thing to show a
"+ Access Group" button against for the Ungrouped section, and the user has explicitly
asked for it.

**New model:** `CatalogUngroupedScope` — a trivial one-row-per-catalog model that exists
solely as a `GroupResourceBinding` target (a `ContentType` to bind against), the same
pattern `CatalogGroup` already uses for being a bindable resource with no own-admin
concept. One row per `Catalog`, created lazily (get-or-create) the first time an admin
attaches a group to the Ungrouped section — never eagerly, consistent with the existing
"viewing the page creates no groups/bindings" guarantee
(`CatalogCurationViewNoEagerGroupCreationTest`), which must keep passing unchanged for
GET.

`user_can_curate_ungrouped(user, catalog)` is reintroduced: same shape as
`user_can_curate_group`, but resolved against this catalog's `CatalogUngroupedScope` row
(if one exists; if none exists yet, nobody is scoped-ungrouped-curator, which is correct
since there's nothing bound). `user_can_curate_any_scope` gains this as a third
alternative (catalog-wide OR any CatalogGroup OR ungrouped-scope).

`CatalogItemCurateView._can_curate_item` gains the ungrouped branch back: for an item in
no `CatalogGroup` within this catalog, curator permission is catalog-wide OR
ungrouped-scope (previously catalog-wide only).

This is a partial, explicit reversal of ADR 0021 §1/§2 and will be written up as ADR
0022 (see "Documentation" below) rather than edited into ADR 0021, since ADR 0021 stays
an accurate record of why the scope was removed at that time; ADR 0022 records why it
comes back and how it differs (explicit per-section binding UI instead of name-matched
dedicated groups).

### 4. New views/URLs for the ungrouped scope

Mirroring the existing `CatalogGroupAccessGroupAddView`/`RevokeView` +
`CatalogGroupCollaboratorCreateView` + `CatalogGroupCollaboratorMemberView` pattern,
scoped to `CatalogUngroupedScope` instead of `CatalogGroup`:

- `CatalogUngroupedAccessGroupAddView` — `POST /catalogs/<pk>/ungrouped/access/add/`,
  url name `catalog_ungrouped_access_group_add`
- `CatalogUngroupedAccessGroupRevokeView` — `POST /catalogs/<pk>/ungrouped/access/<gid>/revoke/`,
  url name `catalog_ungrouped_access_group_revoke`
- `CatalogUngroupedCollaboratorCreateView` — `POST /catalogs/<pk>/ungrouped/access/create/`,
  url name `catalog_ungrouped_access_group_create`
- `CatalogUngroupedCollaboratorMemberView` — same `members/add|<uid>/remove|<uid>/role/`
  suffixes as the CatalogGroup version, under `/catalogs/<pk>/ungrouped/access/<gid>/`,
  url names `catalog_ungrouped_access_group_member_add` /
  `catalog_ungrouped_access_group_member_remove` /
  `catalog_ungrouped_access_group_member_role_update` — exact siblings of
  `catalog_group_access_group_member_add`/`_remove`/`_role_update`, with `cgid` dropped
  from the URL (there is one `CatalogUngroupedScope` per catalog, so `pk` alone
  identifies it — these views resolve the scope row via `catalog.ungrouped_scope`,
  get-or-creating it as noted below, rather than taking a second path segment).

All four lazily get-or-create the catalog's `CatalogUngroupedScope` row before binding —
*except* the GET path (`CatalogCurationView`), which must never create one (so an
untouched Ungrouped section with zero groups renders the empty state, not a scope row
with zero bindings — behaviorally identical, but keeps the no-eager-creation guarantee
simple: "no scope row" and "scope row with no bindings" render the same empty state).

Admin check for all four: same as `CatalogGroupAccessGroupAddView` today —
`user_has_role_on_object(user, catalog, min_level=5)` (there is no parent to inherit from
other than the Catalog itself, same as how a `CatalogGroup`'s admin is its parent
Catalog's).

### 5. Catalog-wide collaborators card (right column) — unchanged

Out of scope per the user's instruction. It keeps its existing "Manage" button + modal
exactly as today, on this page as on every other page that shows it.

## Non-goals

- No change to `CatalogDetailView`, `catalog-detail.html`, `catalog-browse.html`, or any
  other page's Collaborators UI.
- No change to the full-roster vs. curators-only question for `CatalogGroup`'s existing
  modal-based panel elsewhere — this redesign only affects how the *Curation* page
  presents it.
- No change to `CatalogItemCurateView`'s metadata-editing form.
- Ungrouped scope is visible/manageable only from the Curation page; no other page
  surfaces a "+ Access Group" affordance for it.

## Data model

```python
class CatalogUngroupedScope(models.Model):
    catalog = models.OneToOneField(Catalog, on_delete=models.CASCADE, related_name='ungrouped_scope')

    class Meta:
        verbose_name = 'Catalog Ungrouped Scope'
        verbose_name_plural = 'Catalog Ungrouped Scopes'
        db_table = 'pipes_catalog_ungrouped_scopes'

    def __str__(self):
        return f"{self.catalog.name} / Ungrouped"
```

No own fields beyond the FK — it exists purely as a bindable `ContentType`. A catalog
without this row has no bound groups for its Ungrouped section, by definition (there's
nothing to bind to yet). Add it to `pipes/catalog/models.py` alongside `CatalogGroup`,
register it in `pipes/catalog/admin.py` the same way every sibling model is registered
(`list_display = ['id', 'catalog']`, `list_filter = ['catalog']`), and create it via a
plain `makemigrations` (no data migration needed — it's a brand-new, always-empty-at-
first table; the next sequential migration number after the existing
`0006_promote_ungrouped_curators.py`, i.e. `0007_catalogungroupedscope.py`).

## Permission check changes

- `pipes/catalog/utils.py`: add `user_can_curate_ungrouped(user, catalog)`; update
  `user_can_curate_any_scope` to OR it in.
- `pipes/catalog/views/CatalogItemCurateView.py`: `_can_curate_item` — an item in no
  `CatalogGroup` within this catalog is curatable by catalog-wide OR ungrouped-scope
  Curator (previously catalog-wide only).
- `AccessGroupDeleteView._resource_url`/`_build_bound_resources` (`pipes/access/views/`):
  add a branch resolving `CatalogUngroupedScope` to a link back to
  `catalog_curation` (its parent catalog's curation page), same pattern as the existing
  `CatalogGroup` → `catalog_detail` branch. Needed so the generic group-delete-blocked
  page still names this resource sensibly instead of rendering it as an unresolvable
  dangling binding.
- `pipes/access/utils.py:user_is_admin_on_every_binding` — the existing `CatalogGroup`
  branch ("resolve to parent Catalog's admin") gets a sibling branch for
  `CatalogUngroupedScope`, same resolution.
- `pipes/access/views/AccessRoleListView.py` currently enumerates `CatalogGroup`
  `GroupResourceBinding`s by content type to build the catalog section of the
  access-roles page (so a user whose only grant is a `CatalogGroup` binding still shows
  up there). It needs a parallel branch for `CatalogUngroupedScope` bindings — same
  content-type-enumeration pattern, resolving each scope row back to its `catalog` FK —
  or a user whose only grant is via the Ungrouped section's access group becomes
  invisible on that page. Mirror the existing `CatalogGroup.objects.filter(pk__in=...)`
  lookups in that file with a `CatalogUngroupedScope.objects.filter(pk__in=...)`
  equivalent at each of the file's `CatalogGroup`-handling call sites.

## Template/view changes

- `CatalogCurationView.py`: for the Ungrouped section, add an `access` key (parallel to a
  CatalogGroup section's) built the same way via `collaborators_context`, pointed at the
  catalog's `CatalogUngroupedScope` row *if one exists* (GET never creates it — pass
  `None`/omit `access` entirely when no scope row exists yet, and the template renders
  the "+ Access Group" empty state from that absence). When a scope row does exist,
  `collaborators_context` is called with the new ungrouped URL names, exactly as it's
  called today for a `CatalogGroup` section.
- `catalog-curation.html`: replace the per-section "Manage Collaborators" button + modal,
  and this page's own catalog-wide modal wrapper, with the inline access-area markup
  described above. Reuse `partials/group-membership-panel.html` directly (already
  resource-agnostic — takes `group`/`members`/`roles`/`member_add_url`/`is_admin`). Do
  not reuse `collaborators-unified.html` as a whole (it renders the "+ New
  Group"/"Attach Existing Group" controls and the full multi-group list in its own
  shape) — write this page's own section-card markup that lays out one group-per-card
  with the Remove-group button, calling `group-membership-panel.html` for the roster
  piece, and reuses `collab_create_url`/`collab_add_url`/`user_groups` from the same
  `collaborators_context()` dict for the "+ Access Group" / "+ Attach another group"
  forms.

## Documentation

- New ADR `docs/ADRs/0022-catalog-curation-page-inline-access.md`: records the inline
  per-section access area replacing the modal, the one-explicit-group-per-section
  default with an explicit multi-attach escape hatch, and the reintroduced ungrouped
  binding scope (`CatalogUngroupedScope`) with its relationship to ADR 0021 §1/§2 (partial
  reversal, explicit-binding UI rather than name-matched dedicated groups).
- Update `docs/claude/04-adrs-table.md` with the new row and an addendum note on ADR
  0021's row pointing at 0022 for the ungrouped-scope reversal.
- Update `docs/claude/02-project-structures.md`'s catalog section describing
  `CatalogCurationView`/`catalog-curation.html` and the new views/model.
- Update `CLAUDE.md`'s project structure tree (new `CatalogUngroupedScope` model, new view
  files) if file listing granularity warrants it (it currently doesn't enumerate every
  view file, so likely just the new migration/model mention is enough — follow existing
  convention, don't over-list).

## Testing

Exact before/after for every existing assertion that changes:

- `test_catalog_curation.py` has no section-`access`-key assertions for Ungrouped (it
  only checks the item list), so nothing there changes.
- `test_catalog_curator_role.py::CatalogCurationViewTest::test_ungrouped_items_section_has_no_access_panel`
  (currently `self.assertNotIn('access', section)` for `section['kind'] == 'ungrouped'`,
  on a catalog with no `CatalogUngroupedScope` row created in that test's `setUp`): stays
  `assertNotIn('access', section)` **unchanged** — this test never creates a scope row, so
  "no scope row yet" still means no `access` key, consistent with the new rule. No edit
  needed to this specific test.
- `test_catalog_curator_role.py::CatalogGroupScopedCurationTest::test_admin_sees_every_section_each_with_own_access_panel`
  (currently ends with `self.assertNotIn('access', sections['Ungrouped Items'])`, on a
  catalog that likewise never creates a scope row): also stays unchanged for the same
  reason — this test's `setUp` never attaches a group to the Ungrouped section.
- **New test**, same file/class as the one above or a new class
  `CatalogUngroupedScopedCurationTest`: create a `CatalogUngroupedScope` for the test
  catalog, bind an `AccessGroup` to it with a `Curator` `GroupMembership`, then assert
  (a) `sections['Ungrouped Items']['access']` **is** present, (b)
  `access['group_bindings']` contains that group, (c) a user who is only that group's
  Curator sees the Ungrouped section with `can_curate=True`, and (d) that same user's
  `access` dict has `is_admin=False` (read-only) while the Catalog Admin's has
  `is_admin=True`.
- `CatalogCurationViewNoEagerGroupCreationTest` — no assertion changes; add one new
  method `test_viewing_page_as_admin_creates_no_ungrouped_scope` asserting
  `CatalogUngroupedScope.objects.count()` is unchanged by a GET, mirroring the existing
  `test_viewing_page_as_admin_creates_no_access_groups`.

Other coverage:

- New tests for the four ungrouped views (add/revoke/create/member — mirroring
  `test_catalog_collaborator_views.py`'s CatalogGroup coverage: non-admin gets 403,
  admin add/revoke round-trips, attach requires `user_is_group_member`, member
  add/remove/role-update requires `user_is_admin_on_every_binding`), plus
  `user_can_curate_ungrouped` (mirroring `UserCanCurateGroupTest`'s cases) and the
  updated `user_can_curate_any_scope`/`_can_curate_item` branches (an ungrouped-scope
  Curator can curate an item in no `CatalogGroup`; cannot curate an item that IS in a
  `CatalogGroup` they have no grant on).
- New test for `AccessRoleListView` showing a user whose only grant is via
  `CatalogUngroupedScope`.
- Template-level test(s) confirming no `data-bs-toggle="modal"` / `sectionAccessModal`
  markup remains on this page, and that the empty-state "+ Access Group" button and a
  populated group card both render with the expected admin-gated controls, for both a
  `CatalogGroup` section and the Ungrouped section once it has a scope row.
