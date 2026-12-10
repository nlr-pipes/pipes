# ADR 0025 — Anonymous Public Catalog Access

**Date:** 2026-11-02
**Updated:** 2026-11-02, 2026-11-22, 2026-12-09
**Status:** Accepted

---

## Context

Anonymous visitors need to reach public catalog content: browse public catalogs, browse one
catalog's contents, and view an individual item's metadata, without registering or logging in.
The visitor-facing views (`CatalogListView`, `CatalogBrowseView`, `CatalogItemDetailView`,
`CatalogExamplesView`, `MyCatalogView`) therefore do not carry `LoginRequiredMixin`. The
Models/Datasets lists (`CatalogModelListView`, `CatalogDatasetListView`) require login;
an anonymous visitor is redirected to the login page.

Anonymous visitors see only content a Curator has both curated internally and explicitly
approved for public (ADR 0023), in a page layout that doesn't expose internal navigation
(left sidebar directory links, admin/curator actions).

---

## Decision

### 1. The anonymous rule

An anonymous visitor sees a `CatalogItem` only when all of these hold (ADR 0029 §8):

- its `catalog.is_public` is `True`,
- it has a live copy (`live_metadata` is set),
- `approved_public=True`,
- it is not archived.

Only the live copy is ever shown; pending content and status-only rows are never visible to
anonymous requests. `pipes/catalog/helpers/visibility.py:live_items(user, ...)` applies the
rule when `user` is unauthenticated; for a logged-in user the same function applies the
logged-in rule (live copies in catalogs the user can see, no `approved_public` requirement).
Every anonymous-reachable call site (`MyCatalogView`,
`CatalogItemDetailView`, `CatalogBrowseView`, `CatalogExamplesView`) goes through these helpers, so
the rule is defined in one place.

### 2. No login requirement on the visitor-facing views

`CatalogListView`, `CatalogBrowseView`, `CatalogItemDetailView` do not require login. Each
resolves its own admin/curator flags (`is_admin`, `is_curator`, role lookups) through helpers
(`user_has_role_on_object`, `user_can_curate*`, `user_can_curate_item`) that short-circuit to a
non-privileged result for a user with no `pk`, so no further anonymous-specific permission
branching is needed beyond the §1 rule and the `is_public_view` layout branch (§3).

`collaborators_context()`
(`pipes/access/utils.py`) crashed for `AnonymousUser` — it filtered
`AccessGroup.objects.filter(memberships__user=request.user)` where `request.user` is an
`AnonymousUser` instance, which Django's ORM cannot coerce into a FK lookup value
(`TypeError`, not a clean 403/404). Fixed by returning `AccessGroup.objects.none()` for
`user_groups` when `request.user.is_authenticated` is `False`, rather than attempting the
query. This fix is in the shared helper, so it also protects any future anonymous-reachable
page that calls `collaborators_context()`.

### 3. `is_public_view`: a narrow, sidebar-free layout, not a different page

Each visitor-facing view computes `is_public_view = not request.user.is_authenticated`
and threads it into the template as a context flag, rather than building a separate
anonymous-only template. Each affected template branches internally
(`{% if is_public_view %}...{% else %}...{% endif %}`) on the *existing* template file:

- **Container width:** `container` (narrow, same convention as `pipes/docs`' own
  unauthenticated layout and `pipes/home`'s static pages) instead of `container-fluid
  px-4`/`container-fluid` for the authenticated layout.
- **Sidebars:** `left_sidebar_hidden`/`right_sidebar_hidden` set `True` in the view context
  for the public branch — the left sidebar's directory links (Access Groups, Access Roles,
  Configs) have no meaning without an account, and the item detail pages' right column
  (Sources/Collaborators/Record Info) exposes internal attribution and admin controls that
  are never rendered for an anonymous viewer anyway (all gated on `is_admin`, always
  `False`) — so that whole column, and the DB queries that build it
  (`collaborators_context()`, the `source_configs` lookup), are skipped entirely rather than
  computed and then hidden.
- **Content:** item detail pages render only the item's header and metadata table in the
  public branch — no Actions dropdown, no delete/collaborator modals (both already
  `is_admin`-gated, but the public branch's own `{% if is_public_view %}...{% endif %}`
  wrapper ends before those blocks are reached in the template source, so they're visibly
  absent from the rendered page, not merely empty).
- **Catalog list page specifically** (`CatalogListView`/`catalog-list.html`) renders a
  different internal layout for the public branch — one full-width row per catalog, top to
  bottom (no grid, no search, no create-catalog affordance), rather than the authenticated
  page's list/grid toggle — because the two audiences want different things from this page
  (an admin scanning/managing many catalogs vs. a visitor skimming what's publicly
  available), not because of width alone.

This keeps one template file and one view class per page — the alternative (a wholly
separate `catalog-list-public.html`, etc.) was rejected because the authenticated and
anonymous branches share most of their data (the same `catalogs`/`entries`/`metadata_sections`
context keys) and keeping them in one file means a future field added to one layout is
visibly adjacent to its counterpart in the other, rather than needing to be remembered
across two files.

### 4. "Back to Catalog" navigation and catalog/group identification on item detail pages

The public branch of the item page (`catalog-item-detail.html`) shows, above the metadata table,
the item's catalog name (linked to `catalog_browse`) and, if the item has a `group`, that group's
name (`"<Catalog Name> / <Group Name>"`), plus a "← Back to Catalog" button at the top and below
the metadata table. Because each `CatalogItem` belongs to exactly one catalog, the page names the
specific public catalog that made the item reachable.

### 5. Family-aware kind labels resolved per-item, not from session

`active_family_context` (ADR 0011) — the context processor that injects
`kind_labels`/`kind_labels_singular`/`active_family` into every template — returns `{}`
unconditionally for `not request.user.is_authenticated`, and even for a logged-in viewer it
reflects one session-selected family, not necessarily the family of the specific item being
viewed. Neither property is usable for a public, family-mixed catalog page.

Each item already carries its own, permanently-stored `family` on its `Entity` row — no new
field or catalog-level family setting was needed. `CatalogItemDetailView`
resolves `kind_label`/`kind_label_plural` directly via
`get_kind_label(entity.family, kind)` and pass them explicitly into the template context,
used only in the public branch's own page header (the authenticated branch's header and
every page's breadcrumb are unchanged, still reading from the session-based
`kind_labels_singular`, since the question of applying this more broadly to the
authenticated UI was left out of scope — see Consequences). `catalog-browse.html`, which
lists items from potentially many different `CatalogGroup`s/families on one page, uses a
new template filter instead of a single context value — `item_kind_label`
(`pipes/catalog/templatetags/catalog_tags.py`), which takes a `CatalogItem` and resolves its
label from that item's own `entity.family`/`entity.kind`. `catalog-browse.html` uses it in list and grid view, grouped and ungrouped sections, for every viewer.

### 6. New top-nav link for anonymous visitors

`base.html`'s anonymous navbar branch gains a "Catalogs" link (`catalog_list`) alongside
the pre-existing Home/Documentation links, so the newly-public `/catalogs/` page is
actually discoverable without knowing the URL in advance.

---

## Consequences

- No model fields back this ADR; `is_public_view` is a per-request flag, not persisted.
- `collaborators_context()` (`pipes/access/utils.py`) returns an empty `user_groups` queryset
  for an `AnonymousUser` rather than filtering by an unauthenticated user, so it is safe for any
  anonymous-reachable page that calls it. The public branch skips calling it at all.
- `catalog-browse.html`'s per-item kind-label badges and the item page's public header use the
  per-item `entity.family`. The authenticated item-page header and every page's breadcrumb read
  the session-based `kind_labels`/`kind_labels_singular`; extending per-item resolution there is
  left to a future change.
- `pipes/catalog/templatetags/catalog_tags.py` holds `item_kind_label`.
- Tests across the catalog list, browse, item detail and landing views assert
  the anonymous behavior (the model/dataset lists assert a redirect to login): 200 for a public, live, approved item and 404 for a private,
  unapproved, archived or status-only one.
