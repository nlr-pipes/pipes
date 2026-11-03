# ADR 0025 — Anonymous Public Catalog Access

**Date:** 2026-11-02
**Updated:** 2026-11-02
**Status:** Accepted

---

## Context

`get_visible_catalogs`/`get_visible_catalog_items` (ADR 0012, ADR 0020) already define
public visibility rules that include anonymous users (`Catalog.is_public=True`,
`curated_only=True` filtering), but the views that would actually let an anonymous visitor
reach that content — `CatalogListView`, `CatalogBrowseView`,
`CatalogModelDetailView`/`CatalogDatasetDetailView` — all carried `LoginRequiredMixin`,
unconditionally redirecting a logged-out visitor to the login page. `CatalogView`,
`CatalogModelListView`, and `CatalogDatasetListView` had no such mixin and already allowed
anonymous access (ADR 0012), but relied on `curated_only=True` alone — not on whether the
item had also been formally approved for public exposure (ADR 0023) — meaning an internally
curated-but-not-yet-approved item was already indirectly reachable by an anonymous visitor
who guessed its detail URL, once the four still-login-walled views above were opened up.

PIPES needs a public-facing catalog section: visitors with no account should be able to
browse public catalogs, browse one catalog's contents, and view an individual item's full
metadata, without needing to register or log in — but only for content a catalog Admin has
both curated internally and explicitly approved for public (ADR 0023), and in a page layout
that doesn't expose internal navigation (left sidebar directory links, admin/curator
actions) that have no meaning for a logged-out visitor.

---

## Decision

### 1. `require_approved_public`: a second, independent visibility gate

`get_visible_catalog_items(user, kind, curated_only=True, catalog=None,
require_approved_public=False)` gains a fourth filter parameter. When `True`, it
additionally requires `CatalogCurationItem.approved_public=True` (not just
`status=curated`) via the same `catalog=`-scoped-or-OR-across-catalogs pattern
`curated_only` already uses. This is a parameter, not a change to `curated_only`'s own
behavior, because the two checks answer different questions for different audiences:

- A **logged-in**, non-admin internal user still sees a `curated`-but-not-yet-`approved_public`
  item (e.g. while reviewing it, per existing ADR 0020/0022 visibility) — `curated_only=True,
  require_approved_public=False` (the default).
- An **anonymous** visitor requires both — `curated_only=True, require_approved_public=True`.

Every call site reachable by an anonymous request passes
`require_approved_public=not user.is_authenticated`: `CatalogView`,
`CatalogModelListView`, `CatalogDatasetListView`, `CatalogModelDetailView`,
`CatalogDatasetDetailView`, and `CatalogBrowseView`'s own equivalent per-item
`_is_curated()` check (which doesn't go through `get_visible_catalog_items` at all, since it
already has `CatalogCurationItem.status` loaded in bulk for the whole catalog — it now also
loads `approved_public` the same way and additionally requires it when
`is_public_view`). Internal/admin visibility is unchanged by this ADR in every case.

### 2. `LoginRequiredMixin` removed from the four visitor-facing views

`CatalogListView`, `CatalogBrowseView`, `CatalogModelDetailView`,
`CatalogDatasetDetailView` no longer require login. Each already resolves its own
admin/curator flags (`is_admin`, `is_curator`, role lookups) through helpers
(`user_has_role_on_object`, `user_can_curate*`, `get_user_role_on_catalog_item`) that all
short-circuit to a non-privileged result for a user with no `pk` — so no additional
anonymous-specific permission branching was needed in any of the four views beyond the
`require_approved_public` gate above and the `is_public_view` layout branch (§3).

**Bug found and fixed in the same change:** `collaborators_context()`
(`pipes/access/utils.py`) crashed for `AnonymousUser` — it filtered
`AccessGroup.objects.filter(memberships__user=request.user)` where `request.user` is an
`AnonymousUser` instance, which Django's ORM cannot coerce into a FK lookup value
(`TypeError`, not a clean 403/404). Fixed by returning `AccessGroup.objects.none()` for
`user_groups` when `request.user.is_authenticated` is `False`, rather than attempting the
query. This fix is in the shared helper, so it also protects any future anonymous-reachable
page that calls `collaborators_context()`.

### 3. `is_public_view`: a narrow, sidebar-free layout, not a different page

Every one of the four views computes `is_public_view = not request.user.is_authenticated`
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

The public branch of `catalog-model-detail.html`/`catalog-dataset-detail.html` adds, above
the metadata table, the public catalog's name (linked to `catalog_browse`) and, if the item
belongs to a `CatalogGroup` within that catalog, that group's name alongside it
(`"<Catalog Name> / <Group Name>"`) — plus a "← Back to Catalog" button both at the top
(next to the catalog name) and below the metadata table. An item can belong to more than
one `Catalog`; the view resolves `public_catalog = entry.catalogs.filter(is_public=True)
.first()` and, from that, the one `CatalogGroup` (if any) whose `.catalog_id` matches —
i.e. the specific public catalog/section that made this item reachable to an anonymous
visitor, not an arbitrary or first-created catalog the item happens to also belong to.

### 5. Family-aware kind labels resolved per-item, not from session

`active_family_context` (ADR 0011) — the context processor that injects
`kind_labels`/`kind_labels_singular`/`active_family` into every template — returns `{}`
unconditionally for `not request.user.is_authenticated`, and even for a logged-in viewer it
reflects one session-selected family, not necessarily the family of the specific item being
viewed. Neither property is usable for a public, family-mixed catalog page.

Each item already carries its own, permanently-stored `family` on its `Entity` row — no new
field or catalog-level family setting was needed. `CatalogModelDetailView`/
`CatalogDatasetDetailView` now resolve `kind_label`/`kind_label_plural` directly via
`get_kind_label(entity.family, kind)` and pass them explicitly into the template context,
used only in the public branch's own page header (the authenticated branch's header and
every page's breadcrumb are unchanged, still reading from the session-based
`kind_labels_singular`, since the question of applying this more broadly to the
authenticated UI was left out of scope — see Consequences). `catalog-browse.html`, which
lists items from potentially many different `CatalogGroup`s/families on one page, uses a
new template filter instead of a single context value — `item_kind_label`
(`pipes/catalog/templatetags/catalog_tags.py`), which takes a `CatalogItem` and resolves its
label from that item's own `entity.family`/`entity.kind`. This replaced four occurrences of
a hardcoded `{% if item.entity.kind == 'catalog_model' %}Model{% else %}Dataset{% endif %}`
in `catalog-browse.html` (list and grid view, grouped and ungrouped sections) that had
never been family-aware for *any* viewer, logged in or not.

### 6. New top-nav link for anonymous visitors

`base.html`'s anonymous navbar branch gains a "Catalogs" link (`catalog_list`) alongside
the pre-existing Home/Documentation links, so the newly-public `/catalogs/` page is
actually discoverable without knowing the URL in advance.

---

## Consequences

- No new model fields or migrations — `require_approved_public` is a query-time parameter
  reusing the existing `CatalogCurationItem.approved_public` field (ADR 0023); `is_public_view`
  is a per-request, not persisted, flag.
- `get_visible_catalog_items` callers that don't pass `require_approved_public` keep their
  exact prior behavior (parameter defaults to `False`) — `CatalogDetailView`,
  `CatalogItemEditView`, `CatalogUpdateView`, `CatalogModelDeleteView`,
  `CatalogDatasetDeleteView` are all unaffected by this ADR.
- `collaborators_context()`'s anonymous-safety fix (§2) is a defensive fix in a shared
  helper already used by several authenticated-only call sites; it changes behavior only
  for a request where `request.user` is unauthenticated, which was previously impossible to
  reach for any of those call sites and is now reachable via the two item detail views
  (guarded by `is_public_view`, which skips calling it at all in the public branch — so in
  practice this fix is defense-in-depth for a path the public branch itself no longer takes,
  rather than something currently exercised).
- `catalog-browse.html`'s per-item kind-label badges and `catalog-model-detail.html`/
  `catalog-dataset-detail.html`'s *authenticated*-branch header and every page's breadcrumb
  still read from the session-based `kind_labels`/`kind_labels_singular` — only the public
  branch of the two detail pages, and all of `catalog-browse.html` (both branches, via the
  new `item_kind_label` filter), were made family-aware as part of this ADR. Extending the
  same per-item resolution to the authenticated header/breadcrumb, or to
  `CatalogModelListView`/`CatalogDatasetListView`'s own list rendering, is left to a future
  change if the inconsistency (now visible only between a public item's header and its own
  breadcrumb) becomes worth closing everywhere at once.
- `pipes/catalog/templatetags/` is a new package (this app previously had none) — its one
  module, `catalog_tags.py`, holds `item_kind_label`.
- Updated tests across `test_catalog_list_view.py`, `test_catalog_browse_view.py`,
  `test_catalog_model_detail_view.py`, `test_catalog_dataset_detail_view.py`,
  `test_catalog_model_list_view.py`, `test_catalog_dataset_list_view.py`,
  `test_catalog_view.py` — several `test_login_required`-style assertions were replaced
  with assertions of the new, correct anonymous-access behavior (200 for public/approved,
  404 for private/uncurated/unapproved); test fixture helpers (`make_public_catalog`,
  `make_catalog`) gained an `approved_public` parameter, defaulting to `True` where a
  helper's whole purpose is constructing a "fully public" item.
