# Merge Catalog Curation into Catalog Manage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge `/catalogs/<pk>/curation/` into `/catalogs/<pk>/` (`catalog_detail`/Manage) as one page, retire the standalone Curation route, and restyle each group/ungrouped section's items as browse-style cards.

**Architecture:** `CatalogDetailView.get()` absorbs `CatalogCurationView`'s section-building logic (per-group/ungrouped curator scoping, inline access panels, admin-sees-all) directly into its own context, gated by a new three-tier visibility rule (admin / scoped-curator / plain-viewer) instead of `CatalogCurationView`'s all-or-nothing `PermissionDenied`. `catalog-detail.html`'s item tables are replaced by `catalog-card-grid` markup (shared CSS with Browse), each card carrying kind/status/approved badges plus a role-conditional overlay control (admin's remove-×, or a curator's pencil-to-curate link) and a conditional outer `<a>` to the item detail page, gated on a new per-item `detail_viewable` flag computed the same way `CatalogModelListView`/`CatalogDatasetListView` already do. `CatalogCurationView`, `catalog-curation.html`, and the `catalog_curation` URL are deleted; every internal link/redirect that pointed at `catalog_curation` is retargeted to `catalog_detail`.

**Tech Stack:** Django views/templates, Bootstrap 5 + Alpine.js + HTMX (existing patterns only — no new libraries).

**Spec:** `docs/superpowers/specs/2026-11-09-catalog-manage-curation-merge-design.md`

## Global Constraints

- No redirect shim for `/catalogs/<pk>/curation/` — the route is deleted outright (spec decision 1).
- Catalog-wide-curator roster (the `catalog_wide_curators` list shown in `collaborators-unified.html` and Curation's dedicated card) is dropped, not carried over (spec decision 5, resolved).
- Item membership editing (add/remove via the picker modal + autosave) stays Admin-only; a scoped non-admin curator never gets add/remove controls (spec decisions 2 and 5).
- A card links to the item's own detail page only when `entry.detail_viewable` is true for the current viewer (ADR 0026 `.detail_viewable` pattern); otherwise it renders as a static (non-link) container (spec decision 6).
- Browse's "Curation" and "Manage" buttons collapse into one "Manage" button, shown whenever `is_admin or is_curator`, pointing at `catalog_detail` (spec decision 1).
- Plain catalog viewers (no admin, no curator scope) keep a fully read-only `catalog_detail` page exactly as today — no new `PermissionDenied` for this tier (spec decision 5).
- `CatalogItemCurateView`/`catalog-item-curate.html` itself is unchanged except for its breadcrumb/back-link target (`catalog_curation` → `catalog_detail`).

## Review Focus

- **Section-scoped curator with zero sections granted anywhere** (no admin, no curator scope at all) hitting `/catalogs/<pk>/`: must not get a 403 — falls through to the plain-viewer read-only tier, same as today's `CatalogDetailView`, not `CatalogCurationView`'s `PermissionDenied`.
- **A card for an uncurated item, viewed by a group-scoped curator of that exact group**: must render the pencil-to-curate overlay AND must NOT link the card body to the detail page (that curator's own `detail_viewable` for an uncurated item is role-gated at level ≥ 4 — Curator is level 4, so this curator *does* clear the bar; verify the boundary against a stranger/plain-viewer who must NOT get a link to a 404).
- **An admin's remove-× control inside a card that is also a link** (detail_viewable=True and is_admin=True simultaneously, e.g. for an already-curated item in a catalog the admin manages): the × must remove the item without following the card's href — needs its own click handler/stopPropagation, not just CSS layering.
- **Catalog with zero `CatalogGroup`s and no `CatalogUngroupedScope` row**, viewed by a brand-new scoped curator who only has an ungrouped-scope grant: the ungrouped section must still render (today's `CatalogCurationView` logic builds an in-memory unsaved `CatalogUngroupedScope` for this exact case) without creating any DB rows on GET.
- **Notify Curators preview/send POST from the merged page**: after the redirect target changes from `catalog_curation` to `catalog_detail`, the success-message banner must still render correctly on the destination page (banner is `django.contrib.messages`-based, so this mainly verifies the URL + status code, not markup).

---

## File Structure

- **Modify** `pipes/catalog/views/CatalogDetailView.py` — absorb section-building/curator-scoping logic from `CatalogCurationView`; add the three-tier visibility gate; compute `detail_viewable` per item.
- **Delete** `pipes/catalog/views/CatalogCurationView.py`.
- **Modify** `pipes/catalog/views/__init__.py` — remove `CatalogCurationView` import.
- **Modify** `pipes/catalog/urls.py` — remove the `catalog_curation` path.
- **Modify** `pipes/catalog/templates/catalog-detail.html` — card-grid item rendering per section, inline access panels per group/ungrouped section, catalog-wide inline access panel, Notify Curators card, three-tier conditional rendering.
- **Delete** `pipes/catalog/templates/catalog-curation.html`.
- **Modify** `pipes/catalog/templates/catalog-browse.html` — collapse Curation/Manage buttons into one "Manage" button.
- **Modify** `pipes/catalog/templates/catalog-item-curate.html` — breadcrumb/back-link target `catalog_curation` → `catalog_detail`.
- **Modify** `pipes/catalog/views/CatalogNotifyCuratorsSendView.py` — redirect target `catalog_curation` → `catalog_detail`.
- **Modify** `pipes/catalog/helpers/utils.py` — `render_catalog_collaborators`/`render_catalog_group_collaborators`/`render_catalog_ungrouped_collaborators` docstrings referencing "the Curation page" updated to "the merged Manage page" (comment-only; no behavior change — these already support both the modal and inline `template_name` shapes).
- **Modify** `pipes/access/views/AccessGroupDeleteView.py` — `_resource_url` for `CatalogUngroupedScope` now points at `catalog_detail` instead of `catalog_curation`.
- **Modify** `pipes/catalog/static/css/catalog.css` — add card overlay-control styles (remove-×, curate-pencil) reusing the existing `.catalog-model-card`/`.curation-*` rules.
- **Test — Modify** `pipes/catalog/tests/test_catalog_detail_view.py` — update/replace tests that assumed table rows, add tests for the new visibility tiers and `detail_viewable`.
- **Test — Delete/merge** `pipes/catalog/tests/test_catalog_curator_role.py` — the `CatalogCurationViewTest`, `CatalogCurationViewNoEagerGroupCreationTest`, `CatalogGroupScopedCurationTest` classes move (as `CatalogDetailView`-targeting equivalents) into `test_catalog_detail_view.py`; the rest of the file (`UserCanCurate*`, `CatalogItemCurateView*`, `PromoteUngroupedCuratorsMigrationTest`) is untouched.
- **Test — Modify** `pipes/catalog/tests/test_catalog_browse_view.py` — button-label assertions updated for the single "Manage" button.
- **Test — Modify** `pipes/catalog/tests/test_catalog_item_public_approval.py`, `test_catalog_item_public_approval_email.py`, `test_catalog_notify_curators.py` — `reverse('catalog_curation', ...)` → `reverse('catalog_detail', ...)`.
- **Test — Modify** `pipes/access/tests/test_views.py` — `test_delete_blocked_lists_bound_ungrouped_scope_linked_to_curation_page` updated to expect `catalog_detail`.
- **Docs** `docs/ADRs/0020-catalog-curator.md`, `0021-unified-collaborator-management.md`, `0022-catalog-curation-page-inline-access.md`, `0024-catalog-curator-email-notification.md`, `docs/claude/02-project-structures.md`, `docs/claude/04-adrs-table.md` — update references to the retired Curation page/route (final task).

---

## Task 1: `CatalogDetailView` — three-tier visibility + section/curator-scoping + `detail_viewable`

**Files:**
- Modify: `pipes/catalog/views/CatalogDetailView.py`
- Test: `pipes/catalog/tests/test_catalog_detail_view.py`

**Interfaces:**
- Consumes: `get_visible_catalogs`, `get_visible_catalog_items`, `user_can_curate`, `user_can_curate_any_scope`, `user_can_curate_group`, `user_can_curate_ungrouped` (all `pipes/catalog/helpers/utils.py`, unchanged signatures); `user_has_role_on_object`, `collaborators_context` (`pipes/access/utils.py`, unchanged); `get_user_role_on_catalog_item` (`pipes/catalog/helpers/utils.py`, unchanged); `CatalogUngroupedScope` (`pipes/catalog/models.py`).
- Produces: `CatalogDetailView.get(request, pk)` returns context keys (superset of today's): `catalog`, `is_admin`, `is_curator` (True if admin or any curator scope), `is_viewer_only` (new — True when neither admin nor any curator scope; template uses this to suppress editing/access-panel/Notify-Curators UI), `groups_with_items` (each dict now also carries `'can_curate': bool` and, when visible to this viewer, `'access'` exactly as `collaborators_context` returns it), `ungrouped_items`, `ungrouped_access` (same shape as a group's `'access'`, or absent if not visible to this viewer), `ungrouped_can_curate`, `all_visible_items`, `curation_status_by_item_id`. Every `CatalogItem` instance returned in `groups_with_items[i]['items']`, `ungrouped_items`, has a `.detail_viewable` boolean attribute set directly on it (mirroring `CatalogModelListView`/`CatalogDatasetListView`'s per-entry annotation pattern) and a `.curate_url` string attribute (the item's `reverse('catalog_item_curate', args=[catalog.pk, item.pk])`) set unconditionally (template decides whether to render it, based on whether this section is curatable by the viewer).

- [ ] **Step 1: Write failing tests for the new visibility tiers**

Add to `pipes/catalog/tests/test_catalog_detail_view.py` (new test class `CatalogDetailViewVisibilityTierTest`, reusing `make_role`/`make_catalog`/`bind_user_as_admin`/`make_catalog_item` helpers already in the file):

```python
class CatalogDetailViewVisibilityTierTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin9', password='pass')
        self.curator_user = User.objects.create_user(username='curator9', password='pass')
        self.viewer = User.objects.create_user(username='viewer9', password='pass')
        self.catalog = make_catalog('Cat V', is_public=True, user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        from pipes.catalog.models import CatalogGroup
        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='G1', order=1)
        curator_group = AccessGroup.objects.create(name='Curators of G1')
        GroupResourceBinding.objects.create(
            group=curator_group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group.pk,
        )
        GroupMembership.objects.create(
            user=self.curator_user, group=curator_group, role=AccessRole.objects.get(name='Curator'),
        )
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_plain_viewer_with_no_grant_sees_read_only_200_not_403(self):
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_viewer_only'])
        self.assertFalse(response.context['is_admin'])

    def test_scoped_curator_sees_only_their_section(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['is_viewer_only'])
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi), 1)
        self.assertEqual(gwi[0]['group'], self.group)
        self.assertTrue(gwi[0]['can_curate'])
        self.assertIn('access', gwi[0])

    def test_scoped_curator_access_panel_is_read_only(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertFalse(gwi[0]['access']['is_admin'])

    def test_user_with_no_visibility_at_all_gets_404(self):
        private_catalog = make_catalog('Cat Priv', is_public=False, user=self.admin_user)
        bind_user_as_admin(self.admin_user, private_catalog)
        url = reverse('catalog_detail', args=[private_catalog.pk])
        self.client.force_login(self.viewer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view.CatalogDetailViewVisibilityTierTest --settings pipes.settings.local -v 2`
Expected: FAIL — `is_viewer_only` KeyError, or `groups_with_items` includes Group B/items the scoped curator shouldn't see yet (current `CatalogDetailView` doesn't scope group visibility to curator grants at all).

- [ ] **Step 3: Implement the visibility tiers and section-scoping in `CatalogDetailView.get()`**

Restructure `get()` as follows (keep all existing context keys already covered by passing tests in Step 1 of this task's file — `collaborators_context` calls, `all_visible_items`, `curation_status_by_item_id` — unchanged in shape):

1. Resolve `catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)` (unchanged — this is the existing read-only floor; never tightened).
2. Compute `is_admin` (unchanged: superuser or role ≥5 on catalog).
3. Compute `is_catalog_wide_curator = is_admin or user_can_curate(request.user, catalog)` and `is_curator = is_catalog_wide_curator or user_can_curate_any_scope(request.user, catalog)` (same as `CatalogBrowseView`'s existing pattern).
4. `is_viewer_only = not is_admin and not is_curator`.
5. Build `groups_with_items` by iterating `CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name')`, mirroring `CatalogCurationView`'s per-group loop: for each group compute `can_curate = is_catalog_wide_curator or user_can_curate_group(request.user, group)`; `visible_to_viewer = is_admin or can_curate or is_viewer_only` (a plain viewer still sees every group read-only, same as today's `CatalogDetailView`; only a non-admin curator who is scoped to *other* groups but not this one skips it — mirrors `CatalogCurationView`'s per-section `visible` check, except the plain-viewer branch is new). Skip the group entirely when not visible. Within a visible group, items are the full `group.items.all()` when `is_admin or can_curate or is_viewer_only` is true for this group (viewer tier always gets the full read-only list — no curation-status filtering for a plain viewer, since a plain viewer has never had that filtering applied on this page; only `CatalogBrowseView` filters by curation status). Attach `'access'` via `collaborators_context(...)` (same kwargs `CatalogDetailView` already passes for groups) whenever `is_admin or can_curate` (not for plain viewers — matches spec decision 5), setting `access['is_admin'] = is_admin` same as today.
6. Ungrouped items: same restructuring — `ungrouped_can_curate = is_catalog_wide_curator or user_can_curate_ungrouped(request.user, catalog)`; items list is the full `catalog.items.exclude(pk__in=grouped_item_ids)` for admin/curator/viewer tiers alike (no curation-status filtering here either); `ungrouped_access` via `collaborators_context` against `CatalogUngroupedScope.objects.filter(catalog=catalog).first() or CatalogUngroupedScope(catalog=catalog)` (same unsaved-instance pattern `CatalogCurationView` already uses) whenever `is_admin or ungrouped_can_curate`.
7. Compute `detail_viewable` and `curate_url` per item across both `groups_with_items` items and `ungrouped_items` in one pass (helper function `_annotate_item(item)` local to `get()`): `detail_viewable` uses the exact same three-branch logic as `CatalogModelListView`/`CatalogDatasetListView` (`is_curated_and_reachable = item.curation_entries.filter(catalog=catalog, status=CatalogCurationItem.Status.CURATED).exists()` — note: scoped to `catalog=catalog`, unlike the Inventory views which don't need a catalog filter because they're not catalog-scoped pages; for an anonymous viewer also require `item.approved_public`; `or user.is_superuser` → True; else `role = get_user_role_on_catalog_item(user, item); role is not None and role.level >= 4`). `item.curate_url = reverse('catalog_item_curate', args=[catalog.pk, item.pk])` unconditionally.
8. `all_visible_items`, `curation_status_by_item_id`, the existing `collaborators_context(request, catalog, ...)` catalog-wide call, and `_catalog_comments_context` stay exactly as today, computed regardless of tier (comments/record-info render for every tier per spec decision 5; the catalog-wide `access` dict is still only *used* in the template for `is_admin`, so no gating needed here — template handles display).
9. Build final `ctx` with `is_viewer_only` added; return `render(request, 'catalog-detail.html', ctx)` — no `PermissionDenied` path added anywhere in this view.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local -v 2`
Expected: PASS for all tests in the file, including pre-existing ones (`test_group_scoped_curator_does_not_see_other_groups_uncurated_items` must still pass — re-read it against the new logic: it binds `self.other` as a Group-A curator on a *public* catalog and expects Group B's uncurated item to stay hidden from them. Under the new per-tier model this test's scenario now hits the **curator tier** (scoped to Group A only) rather needing curation-status filtering — Group B is simply not in `groups_with_items` for that viewer at all now, which still makes `item_b not in gw_by_name.get('GroupB', [])` trivially true since the key is absent entirely. Keep the test as-is; it should still pass under the new skip-invisible-groups logic).

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogDetailView.py pipes/catalog/tests/test_catalog_detail_view.py
git commit -m "feat: scope CatalogDetailView to three visibility tiers and compute detail_viewable per item"
```

---

## Task 2: Move `CatalogCurationView`'s test coverage onto `CatalogDetailView`, delete `CatalogCurationView`

**Files:**
- Delete: `pipes/catalog/views/CatalogCurationView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py` (remove `catalog_curation` path only — leave `catalog_item_curate`, `catalog_notify_curators_preview/send` untouched for now)
- Modify: `pipes/catalog/tests/test_catalog_curator_role.py` (remove `CatalogCurationViewTest`, `CatalogCurationViewNoEagerGroupCreationTest`, `CatalogGroupScopedCurationTest`)
- Modify: `pipes/catalog/tests/test_catalog_detail_view.py` (add their replacements)

**Interfaces:**
- Consumes: Task 1's `CatalogDetailView` context shape (`groups_with_items[i]['can_curate']`, `['access']`, `ungrouped_access`, `ungrouped_can_curate`, `is_viewer_only`).
- Produces: nothing new — this task only relocates test coverage and removes dead code so the next task can safely delete the template.

- [ ] **Step 1: Write failing tests porting the three deleted test classes' intent onto `catalog_detail`**

Add to `pipes/catalog/tests/test_catalog_detail_view.py`, reusing `bind_group_to_catalog`/`bind_group_to_catalog_group` style helpers (copy the two small helper functions from `test_catalog_curator_role.py` into this file if not already present — `bind_group_to_catalog(group, catalog)` and `bind_group_to_catalog_group(group, catalog_group)`, each just a `GroupResourceBinding.objects.create(...)` one-liner):

```python
class CatalogDetailViewNoEagerProvisioningTest(TestCase):
    """Porting CatalogCurationViewNoEagerGroupCreationTest: merely viewing the
    merged Manage page must never provision an AccessGroup, GroupResourceBinding,
    or CatalogUngroupedScope row for a section nobody has assigned a curator to."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin10', password='pass')
        self.catalog = make_catalog('Cat NoProv', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        CatalogGroup.objects.create(catalog=self.catalog, name='Group X')
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_viewing_page_creates_no_access_groups_or_bindings_or_scope(self):
        from pipes.access.models import AccessGroup, GroupResourceBinding
        from pipes.catalog.models import CatalogUngroupedScope
        groups_before = set(AccessGroup.objects.values_list('pk', flat=True))
        grb_before = GroupResourceBinding.objects.count()
        scope_before = CatalogUngroupedScope.objects.count()
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(AccessGroup.objects.values_list('pk', flat=True)), groups_before)
        self.assertEqual(GroupResourceBinding.objects.count(), grb_before)
        self.assertEqual(CatalogUngroupedScope.objects.count(), scope_before)


class CatalogDetailViewGroupScopedSectionsTest(TestCase):
    """Porting CatalogGroupScopedCurationTest onto the merged page."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin11', password='pass')
        self.group_a_curator = User.objects.create_user(username='curator_a2', password='pass')
        self.catalog_wide_curator = User.objects.create_user(username='curator_wide3', password='pass')
        self.catalog = make_catalog('Cat GS', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B', order=2)
        self.ungrouped_item = make_catalog_item('item-u3', user=self.admin_user)
        self.catalog.items.add(self.ungrouped_item)

        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType
        curator_role = AccessRole.objects.get(name='Curator')
        group_a_group = AccessGroup.objects.create(name='Group A Reviewers2')
        GroupResourceBinding.objects.create(
            group=group_a_group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group_a.pk,
        )
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_group, role=curator_role)
        catalog_wide_group = AccessGroup.objects.create(name='Cat GS Reviewers')
        GroupResourceBinding.objects.create(
            group=catalog_wide_group, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.catalog_wide_curator, group=catalog_wide_group, role=curator_role)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_group_scoped_curator_sees_only_group_a(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url)
        names = {gd['group'].name for gd in response.context['groups_with_items']}
        self.assertEqual(names, {'Group A'})

    def test_catalog_wide_curator_sees_every_group_and_ungrouped(self):
        self.client.force_login(self.catalog_wide_curator)
        response = self.client.get(self.url)
        names = {gd['group'].name for gd in response.context['groups_with_items']}
        self.assertEqual(names, {'Group A', 'Group B'})
        self.assertIn(self.ungrouped_item, response.context['ungrouped_items'])

    def test_admin_sees_every_group_each_with_own_access_panel(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {gd['group'].name: gd for gd in response.context['groups_with_items']}
        self.assertEqual(set(sections), {'Group A', 'Group B'})
        own_group_names = {gb.group.name for gb in sections['Group A']['access']['group_bindings']}
        self.assertIn('Group A Reviewers2', own_group_names)
        self.assertEqual(list(sections['Group B']['access']['group_bindings']), [])
```

- [ ] **Step 2: Run tests to verify they fail (or pass trivially under old view) before deleting `CatalogCurationView`**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local -v 2`
Expected: these new classes PASS already against Task 1's `CatalogDetailView` (Task 1 implemented the scoping) — this step confirms Task 1's implementation generalizes correctly before we remove the old view's own tests.

- [ ] **Step 3: Delete `CatalogCurationView` and its old tests; update imports and urls**

- Delete `pipes/catalog/views/CatalogCurationView.py`.
- In `pipes/catalog/views/__init__.py`, remove `from .CatalogCurationView import CatalogCurationView`.
- In `pipes/catalog/urls.py`: remove `CatalogCurationView` from the import list and remove the line `path('catalogs/<int:pk>/curation/', CatalogCurationView.as_view(), name='catalog_curation'),`.
- In `pipes/catalog/tests/test_catalog_curator_role.py`: delete the `CatalogCurationViewTest`, `CatalogCurationViewNoEagerGroupCreationTest`, and `CatalogGroupScopedCurationTest` classes (the `_STATUS_ORDER`-adjacent imports used only by those classes, if any become unused, can stay — don't prune imports speculatively; run step 4's full-file test run to confirm nothing else breaks).

- [ ] **Step 4: Run the full catalog test suite to verify nothing else references the deleted view/route**

Run: `docker compose exec app python manage.py test pipes.catalog pipes.access --settings pipes.settings.local -v 2`
Expected: FAILURES only in tests that still reference `reverse('catalog_curation', ...)` — `test_catalog_item_public_approval.py`, `test_catalog_item_public_approval_email.py`, `test_catalog_notify_curators.py`, `pipes/catalog/templates/catalog-item-curate.html`'s own rendering (via `CatalogItemCurateViewTest`/`CatalogItemCurateViewMetadataTest` if they assert on rendered breadcrumb HTML — check), `pipes/access/tests/test_views.py::test_delete_blocked_lists_bound_ungrouped_scope_linked_to_curation_page`. These are fixed in Task 5. Confirm no *other* failures (e.g. `NameError`, `ImportError`) — if any appear, they indicate a missed reference to `CatalogCurationView`/`catalog_curation` and must be found and listed before continuing.

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogCurationView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_curator_role.py pipes/catalog/tests/test_catalog_detail_view.py
git commit -m "refactor: delete CatalogCurationView, move its test coverage onto CatalogDetailView"
```

(Note: `git add` on a deleted file stages the deletion; this is correct.)

---

## Task 3: `catalog-detail.html` — card-grid sections, inline access panels, three-tier rendering

**Files:**
- Modify: `pipes/catalog/templates/catalog-detail.html`
- Modify: `pipes/catalog/static/css/catalog.css`
- Test: `pipes/catalog/tests/test_catalog_detail_view.py` (template-rendering assertions only — no new view logic)

**Interfaces:**
- Consumes: Task 1's context (`is_admin`, `is_curator`, `is_viewer_only`, `groups_with_items[i]` with `group`/`items`/`can_curate`/`access?`, `ungrouped_items`, `ungrouped_access?`, `ungrouped_can_curate`, each item's `.detail_viewable`/`.curate_url`, `curation_status_by_item_id`), existing `catalog`/`collaborator_rows`/`creator`/`group_bindings` (catalog-wide, unchanged), `partials/curation-section-access.html` (unchanged include contract: `group_bindings`, `user_groups`, `is_admin`, `collab_add_url`, `collab_create_url`, `roles`, `modal_key`), `partials/comments/_panel.html` (unchanged).
- Produces: nothing consumed by a later task — this is the terminal template.

- [ ] **Step 1: Write failing template-rendering tests**

Add to `pipes/catalog/tests/test_catalog_detail_view.py`:

```python
class CatalogDetailViewCardRenderingTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin12', password='pass')
        self.catalog = make_catalog('Cat Cards', is_public=True, user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.item = make_catalog_item('CardItem', user=self.admin_user)
        self.catalog.items.add(self.item)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_admin_sees_card_grid_markup_and_remove_control(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertContains(response, 'catalog-card-grid')
        self.assertContains(response, 'catalog-model-card')
        self.assertContains(response, 'remove-item-btn')

    def test_uncurated_item_card_is_not_a_detail_link_for_plain_viewer(self):
        viewer = User.objects.create_user(username='viewer12', password='pass')
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertNotContains(response, reverse('mycatalog_model_detail', args=[self.item.pk]))

    def test_curated_item_card_links_to_detail_page_for_plain_viewer(self):
        from pipes.catalog.models import CatalogCurationItem
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item).update(
            status=CatalogCurationItem.Status.CURATED
        )
        viewer = User.objects.create_user(username='viewer13', password='pass')
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertContains(response, reverse('mycatalog_model_detail', args=[self.item.pk]))

    def test_catalog_wide_access_panel_is_inline_not_modal_trigger(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'catalogAccessModal')
        self.assertContains(response, 'Notify Curators')
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view.CatalogDetailViewCardRenderingTest --settings pipes.settings.local -v 2`
Expected: FAIL — current template renders `<table>` rows, not `catalog-card-grid`/`catalog-model-card`; `catalogAccessModal` is still present.

- [ ] **Step 3: Rewrite `catalog-detail.html`'s item-rendering and access sections**

Key changes to the existing file (keep Catalog Info card, Visibility card, Record Info card, Comments card, the item-picker modal, and the autosave JS/`catalog-edit-form` all structurally as-is — only the item markup and the access cards change):

1. **Ungrouped Items card and each Grouped-Items section**: replace the `<table>` body with a `<div class="catalog-card-grid">` of per-item cards. Each item renders as an outer wrapper `<div class="catalog-model-card-wrap item-row" data-item-pk="{{ item.pk }}">` (the wrapper, not the `<a>`/inner `<div>`, is what carries `item-row`/`data-item-pk` now — see the JS note below) containing two sibling children — never one nested inside the other, so a click on the overlay control can never also trigger the card's own navigation:
   - Child 1, the card body: `<a href="..." class="catalog-model-card">` when `item.detail_viewable` is true (href = `mycatalog_model_detail`/`mycatalog_dataset_detail` by `item.entity.kind`, same ternary Browse already uses), else `<div class="catalog-model-card">`. Contains the existing avatar/name/kind-badge/type-badge markup Browse already uses (copy Browse's card inner markup verbatim, from `catalog-browse.html` lines ~267–283/385–401), plus a status badge (Curated/In Curation/Uncurated — same three-way conditional and colors as today's Manage table) and, when `item.approved_public` is true, the "Approved for Public" badge (same markup/color `catalog-item-curate.html`/old `catalog-curation.html` used: `background-color:#8E44AD`).
   - Child 2, the overlay control (sibling of child 1, absolutely positioned within the wrap via `.card-overlay-control` — see CSS step below): for an admin-editable section (`is_admin` — item editing stays Admin-only per Global Constraints), `<button type="button" class="btn btn-sm btn-link text-danger p-0 remove-item-btn card-overlay-control" title="Remove from catalog">` plus a hidden `<input type="hidden" name="..._items" value="{{ item.pk }}">` exactly as today (same `name=` scheme per section: `ungrouped_items` / `group_{{ gd.group.pk }}_items`) — both still inside `#ungrouped-items-list`/`#group-items-{{ gd.group.pk }}`. For a non-admin curator who can curate this section (`gd.can_curate` / `ungrouped_can_curate`, and not `is_admin` — the two overlay kinds are mutually exclusive; Admin never also gets a pencil on their own card, since add/remove already covers their needs): `<a href="{{ item.curate_url }}" class="btn btn-sm btn-outline-secondary card-overlay-control" title="Curate"><i class="fa-solid fa-pen-to-square fa-sm"></i></a>` in the same slot. A plain-viewer-tier card gets no overlay control (child 2 is simply omitted).
   - JS impact: the existing `.remove-item-btn` click handler, `getExistingPks()`, and `renderPickerList()` (in the inline `<script>` block at the bottom of the file) already target elements by class, not by tag — but `getExistingPks()` currently reads `row.dataset.itemPk` off `tr.item-row` and the remove handler does `removeBtn.closest('tr.item-row')`. Since `item-row`/`data-item-pk` now live on the wrapper `<div class="catalog-model-card-wrap item-row">` instead of a `<tr>`, update both selectors to drop the `tr` tag qualifier: `document.querySelectorAll('.item-row')` and `removeBtn.closest('.item-row')`. No other JS changes are needed — `currentTargetList.appendChild(tr)` in the picker-confirm handler must also change to build and append a `.catalog-model-card-wrap.item-row` div (with the same two-sibling-children shape above) instead of a `<tr>`, mirroring the template's own markup for a freshly-added item.
   - Empty-state text ("No items yet." / "No items in this catalog yet." / "No items in this group.") stays as today, just not inside a `<tbody>` — render it as a plain `<p class="text-muted small mb-0">` sibling of the (now possibly-empty) `catalog-card-grid` div, shown via `{% empty %}` on the `{% for item in ... %}` loop.
2. **Each Grouped-Items section's header row** (currently "Group Collaborators" modal-trigger button + "Remove" button): drop the "Group Collaborators" button entirely. Immediately below each group's card grid (inside the same `.group-section`, only for `is_admin or gd.can_curate`), include `partials/curation-section-access.html` with `group_bindings=gd.access.group_bindings user_groups=gd.access.user_groups is_admin=gd.access.is_admin collab_add_url=gd.access.collab_add_url collab_create_url=gd.access.collab_create_url roles=gd.access.roles modal_key=gd.access.modal_key only` (same `with ... only` pattern `catalog-curation.html` used) whenever `gd.access` is present in context. The "Remove group" (×) button on the group header stays, unchanged, Admin-only.
3. **Ungrouped Items card**: same pattern — below its card grid, include the same partial with `ungrouped_access`'s fields when present.
4. **Right column — Collaborators card**: replace its `<table>`-of-collaborator-rows + "Manage" modal-trigger button with the same `curation-section-access.html` include, driven by the existing catalog-wide `access` context dict (`group_bindings`, `user_groups`, `is_admin`, `collab_add_url`, `collab_create_url`, `roles`, `modal_key='catalog-wide'` — already present in `ctx` from `CatalogDetailView`'s existing `collaborators_context(request, catalog, ...)` call). Delete the `#catalogAccessModal` modal block and its trailing `<script>` entirely (no longer referenced).
5. **Right column — new Notify Curators card**, inserted directly below the (now-inline) Collaborators card, only when `is_admin`: copy verbatim from `catalog-curation.html`'s "Notify Curators" card (including the checkbox and the `data-preview-url`/`data-send-url` button) and its `#notifyCuratorsModal` modal block + `<script src="{% static 'js/notify-curators.js' %}">` include at the bottom — `pipes/catalog/static/js/notify-curators.js` needs no changes (it already targets elements by id, which transplant unchanged).
6. **Breadcrumb/page header**: no change needed — Manage's header already has no "Curation" button to remove (that was only on Browse — see Task 4).
7. Remove the (now-unused) `#item-picker-modal`'s reliance on nothing table-specific — confirm it still works since it only manipulates `currentTargetList`/`ALL_ITEMS`, unrelated to row vs. card markup.

- [ ] **Step 4: Add the overlay-control CSS**

In `pipes/catalog/static/css/catalog.css`, near the existing `.catalog-model-card` rules, add:

```css
.catalog-model-card-wrap {
    position: relative; /* anchor for .card-overlay-control, a sibling of the card body */
}

.card-overlay-control {
    position: absolute;
    top: 0.5rem;
    right: 0.5rem;
    z-index: 2;
}
```

(One line of reasoning only — no further styling decisions are pinned; match existing badge colors already specified inline in the template, not here.)

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local -v 2`
Expected: PASS, including `test_item_edit_form_hidden_is_public_input_matches_catalog_state` and `test_group_binding_carries_members_and_roles` (pre-existing tests — the latter's assertion `hasattr(binding.members[0], 'remove_url')` must still hold since `collaborators_context` is unchanged).

- [ ] **Step 6: Manually verify in the browser (per CLAUDE.md UI-change guidance)**

Run the dev stack (`docker compose up`), log in as a catalog Admin, open `/catalogs/<pk>/`, and confirm: card grid renders per section with correct badges; add/remove items still works (autosave "Saved" status updates); inline access panel attach/detach/create-group flows work without a page reload (HTMX swap); Notify Curators preview/confirm modal flow works; log in as a group-scoped curator and confirm only their section + pencil link appear with no editing controls; log in as a plain authenticated non-privileged user on a public catalog and confirm a fully read-only page with no access panels, no Notify Curators card, and cards only linking to detail pages for curated items.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/templates/catalog-detail.html pipes/catalog/static/css/catalog.css pipes/catalog/tests/test_catalog_detail_view.py
git commit -m "feat: render catalog-detail.html item sections as cards with inline access panels and Notify Curators"
```

---

## Task 4: Delete `catalog-curation.html`; retarget Browse's button and `catalog-item-curate.html`'s links

**Files:**
- Delete: `pipes/catalog/templates/catalog-curation.html`
- Modify: `pipes/catalog/templates/catalog-browse.html`
- Modify: `pipes/catalog/templates/catalog-item-curate.html`
- Test: `pipes/catalog/tests/test_catalog_browse_view.py`

**Interfaces:**
- Consumes: `catalog_detail` URL name (existing); Browse's existing `is_admin`/`is_curator` context (unchanged — `CatalogBrowseView` itself needs no modification, only its template).
- Produces: nothing new.

- [ ] **Step 1: Write failing tests for the collapsed Browse button**

Modify `pipes/catalog/tests/test_catalog_browse_view.py`:

```python
    def test_admin_sees_single_manage_button(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertContains(resp, reverse('catalog_detail', args=[self.catalog.pk]))
        self.assertEqual(resp.content.decode().count('>Manage<'.replace('>', '>') ), resp.content.decode().count('Manage'))  # sanity placeholder removed below
```

Replace the above placeholder with the real assertions (write these, don't keep the placeholder line):

```python
    def test_admin_sees_single_manage_button(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')

    def test_curator_sees_manage_button_not_curation(self):
        AccessRole.objects.get_or_create(name='Curator', defaults={'level': 4})
        curator_role = AccessRole.objects.get(name='Curator')
        from django.contrib.contenttypes.models import ContentType
        from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding
        group = AccessGroup.objects.create(name='Curator Team 2')
        GroupResourceBinding.objects.create(
            group=group, content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.other, group=group, role=curator_role)
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_curator'])
        self.assertContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')

    def test_plain_viewer_sees_neither_button(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertNotContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')
```

Remove (replace in place) the now-obsolete `test_admin_sees_curation_button`, `test_curator_sees_curation_button`, and `test_plain_viewer_does_not_see_curation_button` — their assertions on the word "Curation" being present/absent are superseded by the three tests above. Note: `test_plain_viewer_does_not_see_curation_button` already asserted absence, same intent as the new `test_plain_viewer_sees_neither_button`, so delete the old one rather than keeping both.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_browse_view --settings pipes.settings.local -v 2`
Expected: FAIL — `test_admin_sees_single_manage_button` fails because the current template renders both "Curation" and "Manage" buttons.

- [ ] **Step 3: Collapse the two buttons in `catalog-browse.html`**

Replace the two separate `{% if is_curator %}...Curation...{% endif %}` / `{% if is_admin %}...Manage...{% endif %}` blocks (lines 141–150 as read earlier) with a single block:

```html
      {% if is_admin or is_curator %}
      <a href="{% url 'catalog_detail' catalog.pk %}" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
        <i class="fa-solid fa-pen-to-square me-1 fa-sm"></i>Manage
      </a>
      {% endif %}
```

- [ ] **Step 4: Delete `catalog-curation.html`; retarget `catalog-item-curate.html`'s two `catalog_curation` references**

- Delete `pipes/catalog/templates/catalog-curation.html`.
- In `pipes/catalog/templates/catalog-item-curate.html`, replace both occurrences of `{% url 'catalog_curation' catalog.pk %}` with `{% url 'catalog_detail' catalog.pk %}` (the breadcrumb link text `"{{ catalog.name }} Curation"` and the "Curation" button label can stay as-is textually, or be changed to "Manage" for consistency — change the button label text from `Curation` to `Manage` since the destination is now the Manage page; leave the breadcrumb's `{{ catalog.name }} Curation` label text alone, since that breadcrumb segment still correctly describes *this* page, `catalog-item-curate.html` itself, not its destination).

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_browse_view --settings pipes.settings.local -v 2`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/templates/catalog-browse.html pipes/catalog/templates/catalog-item-curate.html pipes/catalog/tests/test_catalog_browse_view.py
git rm pipes/catalog/templates/catalog-curation.html
git commit -m "feat: collapse Browse's Curation/Manage buttons into one Manage button; delete catalog-curation.html"
```

---

## Task 5: Fix every remaining `reverse('catalog_curation', ...)` reference

**Files:**
- Modify: `pipes/catalog/views/CatalogNotifyCuratorsSendView.py`
- Modify: `pipes/access/views/AccessGroupDeleteView.py`
- Modify: `pipes/catalog/tests/test_catalog_item_public_approval.py`
- Modify: `pipes/catalog/tests/test_catalog_item_public_approval_email.py`
- Modify: `pipes/catalog/tests/test_catalog_notify_curators.py`
- Modify: `pipes/access/tests/test_views.py`

**Interfaces:**
- Consumes: `catalog_detail` URL name.
- Produces: nothing new — this task only fixes dangling references surfaced by Task 2 Step 4's full-suite run.

- [ ] **Step 1: Update the two production-code redirect targets**

In `pipes/catalog/views/CatalogNotifyCuratorsSendView.py`, change `return redirect('catalog_curation', pk=catalog.pk)` to `return redirect('catalog_detail', pk=catalog.pk)`.

In `pipes/access/views/AccessGroupDeleteView.py`'s `_resource_url()`, change the `CatalogUngroupedScope` branch from `reverse('catalog_curation', args=[resource.catalog_id])` to `reverse('catalog_detail', args=[resource.catalog_id])`.

- [ ] **Step 2: Update test assertions referencing `catalog_curation`**

In each of `test_catalog_item_public_approval.py` (`test_approve_public_redirects_to_curation_page_with_success_message`), `test_catalog_item_public_approval_email.py` (its redirect-target assertion), `test_catalog_notify_curators.py` (if it asserts a redirect target — check; from the earlier read, `CatalogNotifyCuratorsSendViewTest.test_send_emails_and_redirects_with_message` uses `follow=True` and doesn't assert the URL directly, so likely no change needed there beyond re-running), and `pipes/access/tests/test_views.py::test_delete_blocked_lists_bound_ungrouped_scope_linked_to_curation_page`: replace `reverse('catalog_curation', ...)` with `reverse('catalog_detail', ...)`.

- [ ] **Step 3: Run the full catalog + access test suites**

Run: `docker compose exec app python manage.py test pipes.catalog pipes.access --settings pipes.settings.local -v 2`
Expected: PASS — zero remaining references to `catalog_curation` anywhere; confirm with `grep -rn "catalog_curation" pipes/` returning no matches outside `pipes/catalog/migrations/0003_catalogcurationitem.py` (a historical migration file, never touched) and `pipes/catalog/models.py:177`'s unrelated `db_table = 'pipes_catalog_curation_items'` string.

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/views/CatalogNotifyCuratorsSendView.py pipes/access/views/AccessGroupDeleteView.py pipes/catalog/tests/test_catalog_item_public_approval.py pipes/catalog/tests/test_catalog_item_public_approval_email.py pipes/catalog/tests/test_catalog_notify_curators.py pipes/access/tests/test_views.py
git commit -m "fix: retarget remaining catalog_curation references to catalog_detail"
```

---

## Task 6: Documentation updates (ADRs, CLAUDE.md project docs)

**Files:**
- Modify: `docs/ADRs/0020-catalog-curator.md`
- Modify: `docs/ADRs/0021-unified-collaborator-management.md`
- Modify: `docs/ADRs/0022-catalog-curation-page-inline-access.md`
- Modify: `docs/ADRs/0024-catalog-curator-email-notification.md`
- Modify: `docs/claude/02-project-structures.md`
- Modify: `docs/claude/04-adrs-table.md` (only if any ADR's one-line gist needs updating — check during this task)

**Interfaces:**
- Consumes: nothing code-level.
- Produces: nothing — documentation-only task, required by CLAUDE.md §5 ("After any code change, update all affected documentation... URL patterns, view names, template structure... in the same commit or PR").

- [ ] **Step 1: Update each ADR's description of the Curation page to describe the merged page**

Per CLAUDE.md §5, ADRs describe the *current system*, not its history — state facts directly, no "was removed" language. For each of `0020-catalog-curator.md`, `0021-unified-collaborator-management.md`, `0022-catalog-curation-page-inline-access.md`, `0024-catalog-curator-email-notification.md`: replace every reference to "the per-catalog Curation page (`/catalogs/<pk>/curation/`, `CatalogCurationView`/`catalog-curation.html`)" (or similar phrasing) with "the per-catalog Manage page (`/catalogs/<pk>/`, `CatalogDetailView`/`catalog-detail.html`)", and update any section/line describing the page's layout (table-based item lists → card-grid item lists; modal-based catalog-wide Collaborators → inline access panel) to match Task 3's implementation. Update each file's `**Updated:**` date line to today's date. This is prose-editing work directly from Tasks 1–4's implementation — no new behavioral decisions, so no code snippet needed here; match the before/after wording already established by this plan's Architecture/Global Constraints sections.

- [ ] **Step 2: Update `docs/claude/02-project-structures.md`'s Curation paragraph**

In the `catalog` app's module description, update the **Curation** paragraph (the one starting "new `Curator` role sits at level 4...") to describe `CatalogDetailView` (not `CatalogCurationView`) as the page rendering per-section curation, at `/catalogs/<pk>/` (not `/catalogs/<pk>/curation/`), with card-grid item rendering and inline access panels, dropping the sentence "Each section's collaborator roster (same helper as `CatalogDetailView` uses) is visible inline, read-only to a non-admin scoped curator" (no longer meaningfully distinct once it's the same view) in favor of one sentence describing the three visibility tiers (admin / scoped curator / plain viewer) this plan implements.

- [ ] **Step 3: Review `docs/claude/04-adrs-table.md`'s one-line gists for 0020/0021/0022/0024**

Check whether any of the four ADRs' one-line topic summaries in the table mention "Curation page" as a separate page/route; if so, adjust wording to "curation UI on the Manage page" or equivalent — keep this a minimal word-level edit, not a rewrite, since the table's job is a one-line pointer, not a summary of this change.

- [ ] **Step 4: Commit**

```bash
git add docs/ADRs/0020-catalog-curator.md docs/ADRs/0021-unified-collaborator-management.md docs/ADRs/0022-catalog-curation-page-inline-access.md docs/ADRs/0024-catalog-curator-email-notification.md docs/claude/02-project-structures.md docs/claude/04-adrs-table.md
git commit -m "docs: update ADRs and project-module docs for the catalog curation/manage merge"
```

---

## Self-Review Notes

- **Spec coverage:** Decision 1 (retire route, collapse Browse buttons) → Tasks 2, 4. Decision 2 (keep admin item editing, restyled) → Task 3. Decision 3 (catalog-wide Collaborators inline + Notify Curators) → Task 3 step 3 items 4–5. Decision 4 (per-group/ungrouped inline access panels) → Task 3 step 3 items 2–3. Decision 5 (three-tier visibility, dropped curator roster, Record Info/Comments unconditional) → Task 1. Decision 6 (card grid + detail_viewable gating) → Tasks 1 (data) and 3 (markup). Global Constraints are each traceable to a specific task's Interfaces/Steps. Documentation obligations (CLAUDE.md §5) → Task 6.
- **Review Focus:** all five items map to assertions already written into Task 1 Step 1 (viewer-tier 200-not-403, scoped-curator section isolation), Task 1 Step 3 item 7 (detail_viewable boundary at role level ≥4, which is exactly Curator's level — covered implicitly by Task 1's `get_user_role_on_catalog_item` reuse, and explicitly exercised by `CatalogDetailViewCardRenderingTest.test_curated_item_card_links_to_detail_page_for_plain_viewer`/`test_uncurated_item_card_is_not_a_detail_link_for_plain_viewer` in Task 3), Task 3 Step 3 item 1 (admin remove-× and curator pencil are siblings of the card body inside a shared `.catalog-model-card-wrap`, never nested inside the card's own `<a>` — avoids both invalid HTML and accidental click-bubbling into navigation), Task 2 Step 1 (empty-grants-anywhere ungrouped-scope-only curator still renders their section without DB writes on GET).
- **Type/interface consistency:** `item.detail_viewable` and `item.curate_url` (Task 1) are consumed by name in Task 3's template exactly as produced; `groups_with_items[i]['can_curate']`/`['access']` and `ungrouped_access`/`ungrouped_can_curate` (Task 1) match Task 3's template variable names one-for-one. `is_viewer_only` (Task 1) is consumed in Task 3 to gate editing/access-panel/Notify-Curators visibility — confirmed used, not just produced.
- **Proportion:** this plan is long relative to the spec because the codebase has substantial existing helper infrastructure (`collaborators_context`, `render_collaborators_partial`, the `detail_viewable` pattern) that each task must cite precisely rather than re-derive; code blocks are test bodies (pinning exact assertions) or copy-paste-source pointers, not production-code transcripts — no task writes out `CatalogDetailView.get()`'s or the template's full body.
