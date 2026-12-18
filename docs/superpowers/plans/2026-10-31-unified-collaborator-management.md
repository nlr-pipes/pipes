# Unified Collaborator Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Catalog/CatalogGroup's ambiguous "pick a group" dropdown and the bespoke Curator-role mechanism with one consistent Collaborators panel (create-inline-or-attach-existing, full inline membership editing, Curator as a plain role) reused everywhere a group is bound, plus a delete-block page that actually says what's blocking.

**Architecture:** `pipes/access/utils.py` gains small, resource-agnostic group-lifecycle functions (create+bind, add/remove/update member, a last-admin check that spans every resource a group is bound to). Catalog and CatalogGroup each get thin new view classes that call those functions after their own resource-admin permission check — mirroring the existing `Catalog(Group)AccessGroupAddView`/`RevokeView` split already in the codebase. `partials/collaborators.html` is rewritten to drive two explicit actions and inline-editable membership; `pipes/catalog/utils.py`'s Curator permission checks drop their whole dedicated-group mechanism for a plain role+binding query; `CatalogCurationView` stops building its own curator UI and reuses the same panel.

**Tech Stack:** Django views/templates, HTMX partial swaps, plain `TestCase` (no fixtures/factories, per this repo's convention).

**Spec:** `docs/ADRs/0021-unified-collaborator-management.md` — every task below implements one or more of that ADR's numbered decisions; read it first.

## Global Constraints

- Scope is `Catalog` and `CatalogGroup` only — `Entity`/`ConfigRecord` panels are untouched (ADR §context, §6).
- No auto-generated group names anywhere — "+ New Group" always requires the admin to type a name (ADR §4).
- "Attach Existing Group" stays restricted to `AccessGroup.objects.filter(memberships__user=request.user)` — not widened (ADR §4).
- Every membership edit (add/remove/role-change) on a Catalog/CatalogGroup panel is gated on `user_has_role_on_object(user, resource, min_level=5)` — never `user_level_in_group` (ADR §5).
- Admin never implies Curator — every Curator check stays `role__name='Curator'` exact-match, never `level >=` (ADR §1).
- No data migration for existing catalog-wide/per-group dedicated groups — only the `(Ungrouped)` ones are migrated (ADR §1, §8).
- `docker compose exec app python manage.py test <paths> --settings pipes.settings.local` is the only test runner (CLAUDE.md §7) — never a local venv.
- Test files use plain `django.test.TestCase` with local module-level helper functions (`make_role`, `make_catalog`, `bind_user_as_admin`, ...), duplicated per file — no shared fixtures/factories (established convention, confirmed in `test_catalog_curator_role.py`, `test_catalog_detail_view.py`, `test_catalog_access_group_views.py`, `access/tests/test_views.py`).
- After the code changes, CLAUDE.md, `docs/claude/02-project-structures.md`, and ADRs 0003/0012/0020 need their descriptions updated per ADR 0021's Consequences section (CLAUDE.md §5) — this is Task 11.

## Review Focus

- **A group bound to both a Catalog and a CatalogGroup (or two Catalogs) at once**: removing a member from it must check *every* bound resource for a resulting zero-Admin state, not just the one the admin is currently looking at. (Task 1's `group_membership_change_blocked_by` test matrix.)
- **A CatalogGroup whose parent Catalog has no Admin binding reachable through the group being edited** (e.g. parent Catalog's only Admin is a `UserResourceBinding`, not a group): the last-admin check must still see it via `UserResourceBinding`, not only via `GroupMembership`. (Task 1.)
- **"Attach Existing Group" when the admin belongs to zero groups**: the picker must render an empty `<select>` without erroring, and "+ New Group" must still work. (Task 4's `test_user_groups_empty_when_admin_belongs_to_no_groups`.)
- **Deleting a blocked group when it's bound to a mix of a Catalog and a CatalogGroup**: the confirm-delete page must resolve and link both resource types correctly (different `ContentType`s), not just one. (Task 9.)
- **An existing "Curators of X (Ungrouped)" group with a member who is *also already* a catalog-wide Curator**: the migration must not create a duplicate `GroupMembership` or crash on the unique-together constraint when promoting. (Task 8.)

---

## Task 1: Access utils — group lifecycle helpers

**Files:**
- Modify: `pipes/access/utils.py`
- Test: `pipes/access/tests/test_utils.py`

**Interfaces:**
- Produces:
  - `create_and_bind_group(user, resource, name, description=None) -> AccessGroup` — creates an `AccessGroup(name=name, description=description or None)`, grants `user` an `Admin`-role `GroupMembership` on it, binds it to `resource` via `GroupResourceBinding`, returns the group.
  - `add_group_member(group, user_id, role_id) -> str | None` — resolves `User`/`AccessRole` by pk (returns an error string on `DoesNotExist` or if either id is falsy), creates the `GroupMembership` via `get_or_create` (returns an error string if already a member), else returns `None`.
  - `remove_group_member(group, user_id) -> str | None` — returns `group_membership_change_blocked_by(group, user_id, new_role=None)`'s resource as `f'Cannot remove: {resource} would be left with no Admin.'` if blocked, else deletes the membership and returns `None`. No-ops (returns `None`) if the membership doesn't exist.
  - `update_group_member_role(group, user_id, role_id) -> str | None` — resolves `AccessRole` by pk (error string on `DoesNotExist`), returns the blocked-resource error (same message shape as above) if `group_membership_change_blocked_by(group, user_id, new_role=role)` finds one, else updates `GroupMembership.role` and returns `None`.
  - `group_membership_change_blocked_by(group, user_id, new_role) -> object | None` — for every `GroupResourceBinding` on `group`, resolves the bound resource via `binding.content_type.get_object_for_this_type(pk=binding.object_id)`, and returns the first resource that would have zero Admin-level (`level >= 5`) coverage if this one user's membership in this one group were removed (`new_role=None`) or changed to `new_role`. Returns `None` if every bound resource stays covered. Implemented via a new internal `_last_admin_check_excluding_membership(resource, group, user_id, new_role)` that mirrors `last_admin_check`'s two-part check (direct `UserResourceBinding` level>=5 OR any `GroupMembership` level>=5 reachable through a `GroupResourceBinding` on `resource`) but substitutes `new_role`'s level (or `0` if `new_role is None`) for the one membership matching `(group, user_id)` while iterating, instead of excluding a whole binding.

- [ ] **Step 1: Write failing tests for `create_and_bind_group`**

```python
def test_create_and_bind_group_grants_creator_admin_and_binds_resource(self):
    catalog = make_catalog('Cat', user=self.user)
    group = create_and_bind_group(self.user, catalog, 'New Team', 'desc')
    self.assertEqual(group.name, 'New Team')
    self.assertTrue(GroupMembership.objects.filter(user=self.user, group=group, role__name='Admin').exists())
    ct = ContentType.objects.get_for_model(Catalog)
    self.assertTrue(GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=catalog.pk).exists())
```

- [ ] **Step 2: Run to verify it fails** — `docker compose exec app python manage.py test pipes.access.tests.test_utils --settings pipes.settings.local` — expect `ImportError`/`AttributeError: create_and_bind_group`.

- [ ] **Step 3: Implement `create_and_bind_group`** in `pipes/access/utils.py`, following the signature above.

- [ ] **Step 4: Run to verify it passes.**

- [ ] **Step 5: Write failing tests for `add_group_member`**

```python
def test_add_group_member_creates_membership(self):
    ...
def test_add_group_member_duplicate_returns_error_string(self):
    ...
def test_add_group_member_invalid_user_returns_error_string(self):
    ...
```

- [ ] **Step 6: Implement `add_group_member`.**

- [ ] **Step 7: Run to verify Step 5's tests pass.**

- [ ] **Step 8: Write failing tests for `group_membership_change_blocked_by` — the Review Focus matrix**

```python
def test_blocked_when_removing_sole_admin_membership(self):
    # group has exactly one Admin member; group is bound to a catalog with no
    # other Admin binding of any kind -> blocked_by returns that catalog
def test_not_blocked_when_another_admin_membership_remains_in_same_group(self):
def test_not_blocked_when_catalog_has_a_separate_userresourcebinding_admin(self):
    # the catalog's only OTHER admin coverage is a UserResourceBinding, not a
    # GroupMembership — confirms the check still sees it
def test_blocked_resource_identified_when_group_bound_to_two_resources(self):
    # group bound to Catalog A (would lose its last admin) and Catalog B (has
    # another admin) -> blocked_by returns Catalog A specifically, not B
def test_role_change_away_from_admin_is_checked_same_as_removal(self):
    # changing role to Viewer when it was the only Admin membership blocks the
    # same way full removal would
def test_role_change_to_admin_or_unrelated_change_never_blocks(self):
```

- [ ] **Step 9: Implement `_last_admin_check_excluding_membership` and `group_membership_change_blocked_by`.**

- [ ] **Step 10: Run to verify Step 8's tests pass.**

- [ ] **Step 11: Write failing tests for `remove_group_member` / `update_group_member_role`** (thin wrappers — one happy-path test and one blocked-path test each, reusing Step 8's setup shape).

- [ ] **Step 12: Implement `remove_group_member` and `update_group_member_role`.**

- [ ] **Step 13: Run full test file, verify all pass.**

- [ ] **Step 14: Commit.**

```bash
git add pipes/access/utils.py pipes/access/tests/test_utils.py
git commit -m "feat: add resource-agnostic group lifecycle helpers to access utils"
```

---

## Task 2: Catalog collaborator views (create + member management)

**Files:**
- Create: `pipes/catalog/views/CatalogCollaboratorCreateView.py`
- Create: `pipes/catalog/views/CatalogCollaboratorMemberView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_collaborator_views.py`

**Interfaces:**
- Consumes: `create_and_bind_group`, `add_group_member`, `remove_group_member`, `update_group_member_role` (Task 1); `render_collaborators_partial`, `user_has_role_on_object` (existing, unchanged signatures).
- Produces: URL names `catalog_access_group_create`, `catalog_access_group_member_add`, `catalog_access_group_member_remove`, `catalog_access_group_member_role_update` — Task 4 wires `collaborators_context` to build these.

- [ ] **Step 1: Write failing tests for `CatalogCollaboratorCreateView`** (`POST /catalogs/<pk>/access/create/`), in `pipes/catalog/tests/test_catalog_collaborator_views.py`, following `test_catalog_access_group_views.py`'s exact `make_role`/`make_catalog`/`bind_user_as_admin` helper style:

```python
def test_requires_login(self): ...
def test_non_admin_gets_403(self): ...
def test_admin_can_create_and_attach_new_group(self):
    self.client.force_login(self.user)
    self.client.post(self.url, {'name': 'NLR Team', 'description': 'desc'})
    group = AccessGroup.objects.get(name='NLR Team')
    ct = ContentType.objects.get_for_model(Catalog)
    self.assertTrue(GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=self.catalog.pk).exists())
def test_missing_name_returns_error(self): ...
```

- [ ] **Step 2: Run, verify failure** (404 on unresolved URL name / `ImportError`).

- [ ] **Step 3: Implement `CatalogCollaboratorCreateView.post(request, pk)`**: `get_object_or_404(Catalog, pk=pk)`, gate `user_has_role_on_object(request.user, catalog, min_level=5)` (403 otherwise, superuser bypass per existing convention), read `name`/`description` from POST, call `create_and_bind_group`, re-render via `render_collaborators_partial(request, catalog, 'catalog_access_group_create', ...)` — reuse the existing `_ADD_URL`/`_REVOKE_URL` module constants pattern from `CatalogAccessGroupAddView.py`, with a blank-`name` guard returning an error through `render_collaborators_partial` before calling `create_and_bind_group`.

- [ ] **Step 4: Run, verify pass.**

- [ ] **Step 5: Write failing tests for `CatalogCollaboratorMemberView`** (bundles 3 POST actions, mirroring `AccessGroupDetailView`'s `post_add_member`/`post_remove_member` + `AccessGroupMemberRoleUpdateView` bundled into one class since all three share the same resource-admin gate):

```python
def test_add_member_requires_catalog_admin_not_group_admin(self):
    # acting user is Catalog Admin but NOT a member of the group at all —
    # must still succeed, proving the gate is resource-admin not group-internal
def test_add_member_success(self): ...
def test_remove_member_success(self): ...
def test_remove_member_blocked_when_it_would_leave_catalog_without_admin(self):
    self.assertContains(response, 'would be left with no Admin')
def test_update_role_success(self): ...
def test_update_role_blocked_same_as_remove(self): ...
def test_non_catalog_admin_gets_403_for_all_three_actions(self): ...
```

- [ ] **Step 6: Run, verify failure.**

- [ ] **Step 7: Implement `CatalogCollaboratorMemberView`** with methods `post_add_member(request, pk, gid)`, `post_remove_member(request, pk, gid, uid)`, `post_update_role(request, pk, gid, uid)` — each: `get_object_or_404(Catalog, pk=pk)`, gate on `user_has_role_on_object(min_level=5)`, `get_object_or_404(AccessGroup, pk=gid)`, call the matching Task 1 helper, pass the returned error (if any) into `render_collaborators_partial(request, catalog, ...)`.

- [ ] **Step 8: Run, verify pass.**

- [ ] **Step 9: Wire URLs** in `pipes/catalog/urls.py` — add, next to the existing `catalog_access_group_add`/`revoke` lines:
```python
path('catalogs/<int:pk>/access/create/', CatalogCollaboratorCreateView.as_view(), name='catalog_access_group_create'),
path('catalogs/<int:pk>/access/<int:gid>/members/add/', _catalog_collab_member_add, name='catalog_access_group_member_add'),
path('catalogs/<int:pk>/access/<int:gid>/members/<int:uid>/remove/', _catalog_collab_member_remove, name='catalog_access_group_member_remove'),
path('catalogs/<int:pk>/access/<int:gid>/members/<int:uid>/role/', _catalog_collab_member_role, name='catalog_access_group_member_role_update'),
```
following `pipes/access/urls.py`'s exact `_add_member`/`_remove_member` wrapper-function convention (small `@login_required` module-level functions in `urls.py` dispatching to the bundled view's named methods), and add both new view classes to `pipes/catalog/views/__init__.py`'s imports/`__all__`-equivalent list.

- [ ] **Step 10: Run full `test_catalog_collaborator_views.py`, verify all pass.**

- [ ] **Step 11: Commit.**

```bash
git add pipes/catalog/views/CatalogCollaboratorCreateView.py pipes/catalog/views/CatalogCollaboratorMemberView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_collaborator_views.py
git commit -m "feat: add inline create-group and member-management endpoints for Catalog collaborators"
```

---

## Task 3: CatalogGroup collaborator views (create + member management)

**Files:**
- Create: `pipes/catalog/views/CatalogGroupCollaboratorCreateView.py`
- Create: `pipes/catalog/views/CatalogGroupCollaboratorMemberView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_collaborator_views.py` (same file, new test classes)

**Interfaces:**
- Consumes: same Task 1 helpers as Task 2.
- Produces: URL names `catalog_group_access_group_create`, `catalog_group_access_group_member_add`, `catalog_group_access_group_member_remove`, `catalog_group_access_group_member_role_update`.

Mirrors Task 2 exactly, at the `CatalogGroup` level, gated on `user_has_role_on_object(request.user, catalog_group.catalog, min_level=5)` (the parent Catalog, same pattern as the existing `CatalogGroupAccessGroupAddView`/`RevokeView` — a `CatalogGroup` has no own-admin concept).

- [ ] **Step 1: Write failing tests** for `CatalogGroupCollaboratorCreateView` (`POST /catalogs/<pk>/groups/<cgid>/access/create/`) — same shape as Task 2 Step 1, plus one test confirming the gate checks `catalog_group.catalog`, not the group itself: `test_admin_on_parent_catalog_but_not_on_group_can_create` (there is no "admin on a CatalogGroup" concept to even test against, so this test simply confirms the existing parent-catalog-admin pattern still applies unchanged).

- [ ] **Step 2: Run, verify failure.**

- [ ] **Step 3: Implement `CatalogGroupCollaboratorCreateView.post(request, pk, cgid)`**, mirroring Task 2 Step 3 exactly but resolving `CatalogGroup.objects.select_related('catalog')` and gating on `catalog_group.catalog`.

- [ ] **Step 4: Run, verify pass.**

- [ ] **Step 5: Write failing tests** for `CatalogGroupCollaboratorMemberView`, same 7-test shape as Task 2 Step 5.

- [ ] **Step 6: Run, verify failure.**

- [ ] **Step 7: Implement `CatalogGroupCollaboratorMemberView`** with the same 3 bundled methods as Task 2 Step 7, resource = `catalog_group`.

- [ ] **Step 8: Run, verify pass.**

- [ ] **Step 9: Wire URLs** in `pipes/catalog/urls.py`, same pattern, nested under `catalogs/<int:pk>/groups/<int:cgid>/access/...`, and register both view classes in `pipes/catalog/views/__init__.py`.

- [ ] **Step 10: Run full test file, verify all pass.**

- [ ] **Step 11: Commit.**

```bash
git add pipes/catalog/views/CatalogGroupCollaboratorCreateView.py pipes/catalog/views/CatalogGroupCollaboratorMemberView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_collaborator_views.py
git commit -m "feat: add inline create-group and member-management endpoints for CatalogGroup collaborators"
```

---

## Task 4: `collaborators_context` rewrite + `CatalogDetailView` wiring

**Files:**
- Modify: `pipes/access/utils.py`
- Modify: `pipes/catalog/views/CatalogDetailView.py`
- Test: `pipes/catalog/tests/test_catalog_detail_view.py`

**Interfaces:**
- Consumes: the 8 URL names produced by Tasks 2/3.
- Produces: `collaborators_context(...)`'s new return keys, consumed by Task 5's templates:
  - `collab_create_url` (new) — built the same way `collab_add_url` already is, from a new `create_url_name` parameter.
  - Each item in `group_bindings` additionally carries (annotated, same pattern as today's `.revoke_url`): `.members` (that group's `GroupMembership` queryset, `select_related('user', 'role')`, ordered by email), `.member_add_url`, `.member_remove_url(user_pk)` → actually a precomputed per-member `.remove_url`/`.role_update_url` on each membership object (mirroring `curator_scope_context`'s existing `m.remove_url` annotation pattern), and `.roles` = `AccessRole.objects.all().order_by('level')` (module-level query, computed once, attached to the context root, not per-binding — reused across all bindings' role `<select>`s).
  - New optional context key `catalog_wide_curators` — only set when `resource` is a `CatalogGroup` (checked via `isinstance(resource, CatalogGroup)` or an explicit `is_catalog_group` caller-supplied flag — decide whichever reads cleaner once the body is written): the parent catalog's `GroupMembership(role__name='Curator')` rows reachable through any `GroupResourceBinding` on the catalog, `select_related('user')`.

- [ ] **Step 1: Write failing test** in `pipes/catalog/tests/test_catalog_detail_view.py` for the new context shape:

```python
def test_collab_create_url_in_context(self):
    self.client.force_login(self.user)
    response = self.client.get(self.url)
    self.assertIn('collab_create_url', response.context)

def test_group_binding_carries_members_and_roles(self):
    item = make_catalog_item('X', user=self.user)
    self.catalog.items.add(item)
    group = AccessGroup.objects.create(name='G')
    GroupResourceBinding.objects.create(group=group, content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk)
    GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
    self.client.force_login(self.user)
    response = self.client.get(self.url)
    binding = response.context['group_bindings'][0]
    self.assertEqual(len(binding.members), 1)
    self.assertTrue(hasattr(binding.members[0], 'remove_url'))

def test_catalog_group_panel_shows_catalog_wide_curators(self):
    # a Curator-role GroupMembership in a group bound to the Catalog itself
    # must appear in that CatalogGroup's gw['access']['catalog_wide_curators']
    ...

def test_user_groups_empty_when_admin_belongs_to_no_groups(self):
    # Review Focus case: the acting admin (self.user, bound as Catalog Admin via
    # UserResourceBinding, not via any AccessGroup membership) belongs to zero
    # AccessGroups. "Attach Existing Group"'s picker queryset must come back
    # empty without erroring, and the page must still return 200 with
    # collab_create_url present (so "+ New Group" still works).
    self.client.force_login(self.user)
    response = self.client.get(self.url)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(list(response.context['user_groups']), [])
    self.assertIn('collab_create_url', response.context)
```

- [ ] **Step 2: Run, verify failure.**

- [ ] **Step 3: Implement the rewrite** of `collaborators_context` in `pipes/access/utils.py`: add `create_url_name=None` parameter (builds `collab_create_url` the same way `add_url_name` builds `collab_add_url`), annotate each `group_bindings` item's `.members` and each member's `.remove_url`/`.role_update_url` (reverse the new member-management URL names using the existing `prefix`/`resource.pk` args pattern already used for `.revoke_url`), add `'roles': AccessRole.objects.all().order_by('level')` to the base `ctx` dict, and add the `catalog_wide_curators` computation (new, resource-type-conditional) described above. Reuse `pipes.catalog.models.Catalog`/`CatalogGroup` via a local import inside the function (matching this file's existing local-import style for catalog-specific lookups) to avoid a hard app-ordering import at module scope.

- [ ] **Step 4: Run, verify pass.**

- [ ] **Step 5: Update `CatalogDetailView.get()`** to pass the new URL names into both `collaborators_context` calls (top-level Catalog call gets `create_url_name='catalog_access_group_create'`; the per-`CatalogGroup` loop's call gets `create_url_name='catalog_group_access_group_create'`, plus member-management URL names for both — following the existing `add_url_name`/`revoke_url_name`/`add_url_prefix_args`/`revoke_url_prefix_args` call shape already there).

- [ ] **Step 6: Run `pipes.catalog.tests.test_catalog_detail_view`, verify all pass** (including the 6 pre-existing tests in that file — confirm no regression).

- [ ] **Step 7: Commit.**

```bash
git add pipes/access/utils.py pipes/catalog/views/CatalogDetailView.py pipes/catalog/tests/test_catalog_detail_view.py
git commit -m "feat: extend collaborators_context with inline membership data and catalog-wide curator addendum"
```

---

## Task 5: Rewrite the Collaborators panel UI

**Files:**
- Modify: `pipes/access/templates/partials/collaborators.html`
- Create: `pipes/access/templates/partials/group-membership-panel.html`
- Modify: `pipes/catalog/templates/catalog-detail.html` (per-group modal `{% include %}` call's passed context, if any new keys need explicit passing through the `only` keyword — check line ~463's `with ... only` list against Task 4's new keys)

**Interfaces:**
- Consumes: Task 4's `collaborators_context` output shape exactly as documented there.
- Produces: no new context keys — this task is UI-only.

This task has no new Python logic to test — it is manually verified via the browser (per this repo's convention of UI changes being spot-checked with the dev server, since Django template rendering isn't exercised by the `TestCase`s above beyond "does the page return 200 and contain expected context," already covered by Task 4's tests). Write the steps as direct edits + a manual verification checklist, not failing-test-first (there is no new assertable Python behavior here).

- [ ] **Step 1: Design `partials/group-membership-panel.html`** — a reusable sub-partial taking `group`, `members` (that group's annotated membership list from Task 4), `roles`, `member_add_url`, `is_admin` (reusing the panel's existing resource-admin flag) as inputs. Renders: a table (Email | Name | Role | Since | remove-button) — same markup shape as `access-group-members-partial.html` — except each row's role `<select>` posts to that *membership's* precomputed `.role_update_url` (not a URL built from `group.pk`+`access_group_member_role_update` the way the group's own standalone page does), and the remove button posts to `.remove_url`. Below the table, an "Add Member" mini-form (reuse the existing email-search pattern from `access-group-detail.html`'s Alpine.js `userId`/`selectedName` block, condensed) posting to `member_add_url`.

- [ ] **Step 2: Rewrite `partials/collaborators.html`** to:
  - Replace the single "Add a Group" `<select>`+button with two side-by-side actions: a "+ New Group" mini-form (`name`+`description` text inputs, posts to `collab_create_url`) and the existing "Attach Existing Group" `<select>` (posts to `collab_add_url`, unchanged scope).
  - Replace the flat `collaborator_rows` read-only table with, for each `group_bindings` item, a labeled section (`{{ binding.group.name }}`) embedding `{% include "partials/group-membership-panel.html" with group=binding.group members=binding.members roles=roles member_add_url=binding.member_add_url is_admin=is_admin %}`, plus the existing per-binding revoke button (unbind the whole group from this resource) kept as-is.
  - If `catalog_wide_curators` is present in context (CatalogGroup panels only), render it as a read-only list below the main sections, each entry tagged e.g. `[Catalog-wide]` — same visual convention `partials/curator-scope.html` used for `extra_curators` before deletion in Task 7.
  - Keep the `HX-Trigger: collaboratorGranted` behavior and `hx-target="closest .collaborators-panel"` / `hx-swap="outerHTML"` conventions unchanged on every form in both partials, so the existing modal-reload JS in `catalog-detail.html` keeps working untouched.

- [ ] **Step 3: Check `catalog-detail.html`'s per-group modal include** (around line 463) — it currently passes an explicit allowlist of context keys with `only`; add the new keys (`roles`, `catalog_wide_curators` if present) to that `with ... only` list so they survive the `only` restriction.

- [ ] **Step 4: Manual verification** — run the dev server, open a Catalog's page, open its Collaborators modal and a CatalogGroup's Collaborators modal:
  - Confirm "+ New Group" creates a group, binds it, and its (empty) membership is immediately editable without a page reload.
  - Confirm "Attach Existing Group" still only lists the acting admin's own groups, and once attached, its full roster renders immediately.
  - Confirm adding/removing a member and changing a role all work inline, with no navigation away.
  - Confirm a CatalogGroup's panel shows its parent catalog's Curator members read-only, tagged `[Catalog-wide]`.
  - Confirm the existing "unbind this group from this resource" button still works unchanged.

- [ ] **Step 5: Commit.**

```bash
git add pipes/access/templates/partials/collaborators.html pipes/access/templates/partials/group-membership-panel.html pipes/catalog/templates/catalog-detail.html
git commit -m "feat: rewrite Collaborators panel with inline new/existing-group actions and full inline membership editing"
```

---

## Task 6: Unify Curator permission checks — drop the dedicated-group mechanism

**Files:**
- Modify: `pipes/catalog/utils.py`
- Modify: `pipes/catalog/views/CatalogItemCurateView.py`
- Modify: `pipes/access/management/commands/sync_roles.py`
- Test: `pipes/catalog/tests/test_catalog_curator_role.py` (substantially rewritten)

**Interfaces:**
- Produces (replacing everything named in ADR §1's removal list):
  - `user_can_curate(user, catalog) -> bool` — superuser bypass, else `GroupMembership.objects.filter(user=user, role__name='Curator', group__resource_bindings__content_type=ct_catalog, group__resource_bindings__object_id=catalog.pk).exists()`.
  - `user_can_curate_group(user, catalog_group) -> bool` — same shape, `content_type`/`object_id` resolved against `catalog_group`.
  - `user_can_curate_any_scope(user, catalog) -> bool` — `user_can_curate(user, catalog) or any(user_can_curate_group(user, cg) for cg in CatalogGroup.objects.filter(catalog=catalog))` (drops the `user_can_curate_ungrouped` branch entirely).
- Removes: `_find_curator_group`, `_get_or_create_curator_group`, `_user_has_curator_membership`, `_catalog_wide_curator_group_name`, `_catalog_group_curator_group_name`, `_ungrouped_curator_group_name`, `get_or_create_curator_group`, `get_or_create_group_curator_group`, `get_or_create_ungrouped_curator_group`, `find_curator_group`, `find_group_curator_group`, `find_ungrouped_curator_group`, `user_can_curate_ungrouped`, `curator_scope_context` — grep the whole repo for each name after this task to confirm zero remaining references outside this file and the tests being rewritten here.

- [ ] **Step 1: Write failing tests for the rewritten checks**, replacing (not merely extending) the relevant existing classes in `test_catalog_curator_role.py`:

```python
def test_user_can_curate_true_for_curator_role_in_any_group_bound_to_catalog(self):
    # group is a perfectly ordinary AccessGroup — NOT named "Curators of ..." —
    # bound to the catalog, with this user's membership role = Curator
    group = AccessGroup.objects.create(name='Totally Normal Team Name')
    GroupResourceBinding.objects.create(group=group, content_type=ct_catalog, object_id=catalog.pk)
    GroupMembership.objects.create(user=user, group=group, role=curator_role)
    self.assertTrue(user_can_curate(user, catalog))

def test_user_can_curate_false_for_admin_role_same_group(self):
    # Admin-role membership in a group bound to the catalog does NOT satisfy Curator
    ...

def test_user_can_curate_group_scoped_to_one_catalog_group_only(self):
    ...

def test_user_can_curate_any_scope_true_via_catalog_group_membership(self):
    ...

def test_superuser_bypasses_all_checks(self):
    ...
```

- [ ] **Step 2: Run, verify failure** (old tests referencing removed functions will fail to import — delete/replace those test classes in this same step rather than leaving dead references; grep this test file for every removed function name first).

- [ ] **Step 3: Implement the rewrite** in `pipes/catalog/utils.py` — delete the named functions, write the three replacements above.

- [ ] **Step 4: Run, verify Step 1's tests pass.**

- [ ] **Step 5: Update `CatalogItemCurateView._can_curate_item`** to drop the `user_can_curate_ungrouped` branch: an item with no `CatalogGroup` in this catalog can now only be curated via catalog-wide `user_can_curate`. Update/add a test in `test_catalog_curator_role.py` confirming an ungrouped item is curatable by a catalog-wide Curator and NOT curatable by a group-scoped Curator of some other group in the same catalog.

- [ ] **Step 6: Update `sync_roles.py`'s Curator role description string** to drop the dedicated-group framing (ADR Consequences) — e.g. replace "within catalogs they are explicitly assigned to curate" framing with something describing the plain role+binding model; keep level `4` unchanged.

- [ ] **Step 7: Run the full rewritten `test_catalog_curator_role.py`, verify all pass, and fix any remaining references** to removed functions/classes elsewhere in the test suite (grep `pipes/catalog/tests/` and `pipes/access/tests/` for the removed names).

- [ ] **Step 8: Commit.**

```bash
git add pipes/catalog/utils.py pipes/catalog/views/CatalogItemCurateView.py pipes/access/management/commands/sync_roles.py pipes/catalog/tests/test_catalog_curator_role.py
git commit -m "refactor: unify Curator into a plain role+binding check, drop dedicated-group mechanism"
```

---

## Task 7: Simplify `CatalogCurationView` to reuse the unified panel; delete the old Curator UI

**Files:**
- Modify: `pipes/catalog/views/CatalogCurationView.py`
- Modify: `pipes/catalog/templates/catalog-curation.html`
- Delete: `pipes/catalog/views/CatalogCuratorAddView.py`, `CatalogCuratorRemoveView.py`, `CatalogGroupCuratorAddView.py`, `CatalogGroupCuratorRemoveView.py`, `CatalogUngroupedCuratorAddView.py`, `CatalogUngroupedCuratorRemoveView.py`
- Delete: `pipes/catalog/templates/partials/curator-scope.html`
- Modify: `pipes/catalog/views/__init__.py`, `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_curation.py` (or wherever `CatalogCurationView`'s own tests live — confirm exact file via the existing test suite before editing; adjust in place)

**Interfaces:**
- Consumes: Task 4/6's `collaborators_context`/`user_can_curate`/`user_can_curate_group`.
- Produces: `CatalogCurationView`'s context drops the `curator_members`/`catalog_curator_add_url` keys and each section's `curator_scope_context`-derived keys; sections instead carry the exact same `collaborators_context(...)` shape Task 4 built for `CatalogDetailView`'s per-group panels (so `catalog-curation.html` can embed the identical `partials/collaborators.html` include, not a bespoke one).

- [ ] **Step 1: Write failing tests** confirming the new, simpler context shape and that visibility/action rules are unchanged (per ADR §2's explicit "no behavior change" requirement):

```python
def test_admin_sees_every_section_with_no_edit_action_unless_curator_there(self):
    # same assertion as the old test, re-expressed against the new context keys
def test_scoped_curator_sees_only_their_sections(self):
    ...
def test_ungrouped_items_section_has_no_access_panel(self):
    section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
    self.assertNotIn('access', section)  # or whatever key name Step 3 settles on
def test_section_access_panel_matches_catalog_detail_views_shape(self):
    # a group-section's panel context has the same 'group_bindings'/'collab_create_url' keys
```

- [ ] **Step 2: Run, verify failure.**

- [ ] **Step 3: Rewrite `CatalogCurationView.get()`**: for each `CatalogGroup` section, when `is_admin`, build `section['access'] = collaborators_context(request, cg, add_url_name='catalog_group_access_group_add', revoke_url_name='catalog_group_access_group_revoke', create_url_name='catalog_group_access_group_create', add_url_prefix_args=[catalog.pk], revoke_url_prefix_args=[catalog.pk])` exactly as `CatalogDetailView` already does, then `section['access']['is_admin'] = is_admin` (same inherited-admin override). The top-level catalog-wide panel becomes `ctx['access'] = collaborators_context(request, catalog, add_url_name='catalog_access_group_add', revoke_url_name='catalog_access_group_revoke', create_url_name='catalog_access_group_create')` when `is_admin`. The "Ungrouped Items" section gets no `access` key at all — it's a plain item list.

- [ ] **Step 4: Run, verify Step 1's tests pass.**

- [ ] **Step 5: Rewrite `catalog-curation.html`**: replace the bespoke per-section "Manage Curators" modal + `partials/curator-scope.html` include with the exact same modal/include pattern `catalog-detail.html` uses for its per-group panels (`{% include "partials/collaborators.html" with ... resource=section.catalog_group only %}`, sourcing values from `section.access`), reusing the Task 5 panel unchanged. The top-level catalog-wide modal does the same from `ctx['access']`. The "Ungrouped Items" section's card loses its "Manage Curators" button entirely.

- [ ] **Step 6: Delete the 6 old Curator Add/Remove view files and `partials/curator-scope.html`.**

- [ ] **Step 7: Remove their 6 URL patterns from `pipes/catalog/urls.py` and their imports from `pipes/catalog/views/__init__.py`.**

- [ ] **Step 8: Grep the whole repo for `curator_scope_context`, `catalog_curator_add`, `catalog_group_curator_add`, `catalog_ungrouped_curator_add` (and their `_remove` siblings) to confirm zero remaining references** (templates, urls, tests) before proceeding.

- [ ] **Step 9: Run the full `pipes.catalog` test suite, verify all pass and fix any stragglers** the grep in Step 8 missed.

- [ ] **Step 10: Commit.**

```bash
git add pipes/catalog/views/CatalogCurationView.py pipes/catalog/templates/catalog-curation.html pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/
git rm pipes/catalog/views/CatalogCuratorAddView.py pipes/catalog/views/CatalogCuratorRemoveView.py pipes/catalog/views/CatalogGroupCuratorAddView.py pipes/catalog/views/CatalogGroupCuratorRemoveView.py pipes/catalog/views/CatalogUngroupedCuratorAddView.py pipes/catalog/views/CatalogUngroupedCuratorRemoveView.py pipes/catalog/templates/partials/curator-scope.html
git commit -m "refactor: Curation page reuses the unified Collaborators panel; delete bespoke curator-group UI"
```

---

## Task 8: Data migration — promote existing "(Ungrouped)" curator-group members

**Files:**
- Create: `pipes/catalog/migrations/0006_promote_ungrouped_curators.py`
- Test: `pipes/catalog/tests/test_catalog_curator_role.py` (one new test class, using `apps.get_model`-free direct model testing since this migration's logic is pure data manipulation the test can exercise through a plain `TestCase` against real models, applying the migration's own function directly — see Step 1)

**Interfaces:**
- Produces: a `RunPython(forward, migrations.RunPython.noop)` operation. `forward(apps, schema_editor)` logic:
  1. Resolve `AccessGroup`, `GroupResourceBinding`, `GroupMembership`, `AccessRole`, `Catalog`, `ContentType` via `apps.get_model` (historical models, per this app's established `0004`/`0005` convention — never import the real classes).
  2. Find every `GroupResourceBinding` whose `content_type` is `Catalog`'s content type and whose bound `group.name` ends with `' (Ungrouped)'` and starts with `'Curators of '` (the exact historical naming convention from the removed `_ungrouped_curator_group_name`).
  3. For each such binding, resolve the bound `Catalog`, find-or-create (by the exact historical `f'Curators of {catalog.name}'` name, bound the same way `_get_or_create_curator_group` used to) the catalog-wide dedicated group.
  4. For every `GroupMembership` in the "(Ungrouped)" group, `get_or_create` the same `(user, catalog_wide_group)` pair with `role=Curator`, **skipping silently** (not erroring) if that membership already exists — this is the Review Focus case of a member who's already a catalog-wide Curator.
  5. Delete the "(Ungrouped)" group (cascades its `GroupResourceBinding`s and `GroupMembership`s via `on_delete=CASCADE`).

- [ ] **Step 1: Write a failing test** that sets up pre-migration-shaped data with real models (since the forward function's *logic* is what's being tested, not Django's migration-application machinery — call the migration module's `forward` function directly with `django.apps.apps` as a close enough stand-in, following whichever pattern reads more naturally once Step 3 is written; if the historical-vs-real model distinction causes friction, fall back to testing behaviorally by running the actual migration against the test DB via `django.db.migrations.executor.MigrationExecutor`, whichever the implementer finds fits this codebase's near-total absence of existing migration tests most naturally — no dedicated migration-test file exists anywhere in `pipes/catalog/migrations/` or `tests/` to follow as precedent, so use judgment):

```python
def test_migration_promotes_ungrouped_members_to_catalog_wide_and_deletes_legacy_group(self):
    # pre-state: catalog with an "(Ungrouped)" group containing alice (Curator),
    # no pre-existing catalog-wide group
    # post-state: a "Curators of {catalog.name}" group exists with alice as
    # Curator; the "(Ungrouped)" group no longer exists

def test_migration_does_not_duplicate_membership_for_already_catalog_wide_curator(self):
    # pre-state: catalog-wide group already exists with bob as Curator; the
    # "(Ungrouped)" group ALSO has bob as a member
    # post-state: bob has exactly one Curator GroupMembership in the catalog-wide
    # group (no IntegrityError, no duplicate)

def test_migration_leaves_unrelated_groups_untouched(self):
    # a regular "Curators of {catalog.name} / {group.name}" (per-CatalogGroup)
    # dedicated group, and a plain unrelated collaborator group, are both
    # untouched by the migration
```

- [ ] **Step 2: Run, verify failure.**

- [ ] **Step 3: Write the migration file**, `dependencies = [('catalog', '0005_remove_catalogitem_status_rename_curation_status')]` (confirm this is still the latest applied migration before writing — re-check `pipes/catalog/migrations/` listing at implementation time in case Tasks 1-7 didn't add one, which they shouldn't have).

- [ ] **Step 4: Run, verify Step 1's tests pass.**

- [ ] **Step 5: Run `docker compose exec app python manage.py migrate --settings pipes.settings.local`** against the real dev database and manually spot-check: any catalog that had a "(Ungrouped)" group before now has its members as catalog-wide Curators and the legacy group is gone (`docker compose exec app python manage.py shell` + a quick `AccessGroup.objects.filter(name__contains='(Ungrouped)')` count-is-zero check).

- [ ] **Step 6: Commit.**

```bash
git add pipes/catalog/migrations/0006_promote_ungrouped_curators.py pipes/catalog/tests/test_catalog_curator_role.py
git commit -m "feat: migrate existing ungrouped-scope curators to catalog-wide Curator, drop legacy groups"
```

---

## Task 9: Delete-blocked group page — list bound resources with roles, not a bare count

**Files:**
- Modify: `pipes/access/views/AccessGroupDeleteView.py`
- Modify: `pipes/access/templates/access-group-confirm-delete.html`
- Test: `pipes/access/tests/test_views.py` (`AccessGroupDeleteViewTest`)

**Interfaces:**
- Produces: `AccessGroupDeleteView.post`'s blocked-path context gains `bound_resources` — a list of `{'resource': <model instance>, 'url': <str or None>, 'roles': [<AccessRole>, ...]}`, one entry per `GroupResourceBinding` on the group, resolved via `binding.content_type.get_object_for_this_type(pk=binding.object_id)` (returns `None`/skips gracefully if the object no longer exists — a dangling binding — rather than raising); `url` resolved via a small dispatch on the resource's model class (start with `Catalog`→`catalog_detail`, `CatalogGroup`→its parent catalog's `catalog_detail` since `CatalogGroup` has no own detail page, falling back to `None`/no-link for any other bound model so Entity/ConfigRecord bindings — out of scope per ADR but still physically possible data — degrade to an unlinked label rather than erroring); `roles` = the distinct `AccessRole`s held by any member of this group (same for every resource row, per the Q18 correction — a group's role roster doesn't vary by binding).

- [ ] **Step 1: Write failing tests**, extending the existing `AccessGroupDeleteViewTest` class in `pipes/access/tests/test_views.py` (the Review Focus mixed-type case):

```python
def test_delete_blocked_lists_bound_catalog_with_link_and_roles(self):
    # bind the group to a Catalog with an Admin-role membership
    response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
    self.assertContains(response, self.catalog.name)
    self.assertContains(response, reverse('catalog_detail', args=[self.catalog.pk]))
    self.assertContains(response, 'Admin')

def test_delete_blocked_lists_bound_catalog_group_linked_to_parent_catalog(self):
    ...

def test_delete_blocked_mixed_catalog_and_catalog_group_bindings_both_listed(self):
    # Review Focus case: group bound to one Catalog AND one CatalogGroup at once
    ...
```

- [ ] **Step 2: Run, verify failure** (old assertion `assertContains(resp, 'bound to')` on the bare-count message should still exist from before and may now need updating/removing in the same pass if its wording changes — check and adjust).

- [ ] **Step 3: Implement** the `bound_resources` build in `AccessGroupDeleteView.post`, replacing the bare `binding_count` computation.

- [ ] **Step 4: Rewrite `access-group-confirm-delete.html`** to loop `bound_resources`, rendering each as a linked resource name (or plain text if `url` is `None`) followed by its role badges, replacing the single `{{ error }}` count sentence (keep a short intro sentence above the list, e.g. "This group is still bound to the following — remove these first:").

- [ ] **Step 5: Run `AccessGroupDeleteViewTest`, verify all pass** (fix the pre-existing `test_delete_blocked_when_group_has_bindings` test's assertion to match the new page wording/structure rather than leaving it checking for stale copy).

- [ ] **Step 6: Commit.**

```bash
git add pipes/access/views/AccessGroupDeleteView.py pipes/access/templates/access-group-confirm-delete.html pipes/access/tests/test_views.py
git commit -m "feat: delete-blocked group page lists every bound resource with its roles, not a bare count"
```

---

## Task 10: Full regression pass

**Files:** none (verification only)

- [ ] **Step 1:** `docker compose exec app python manage.py makemigrations --check --dry-run --settings pipes.settings.local` — expect "No changes detected."

- [ ] **Step 2:** `docker compose exec app python manage.py test pipes.access pipes.catalog --settings pipes.settings.local` — expect all pass. Fix any failures surfaced by cross-task interaction before proceeding (e.g. a test in an untouched file that happened to assert on now-removed context keys).

- [ ] **Step 3:** `docker compose exec app python manage.py check --settings pipes.settings.local` — expect no issues.

- [ ] **Step 4:** Grep the whole repo one final time for every name in ADR 0021 §1's removal list (`_find_curator_group`, `get_or_create_curator_group`, `curator_scope_context`, etc.) and the 6 deleted view class names, confirming zero remaining references anywhere (code, templates, tests, docs other than the ADR itself and this plan).

- [ ] **Step 5:** Manual smoke test via the dev server, per the ADR's own scenarios: create a Catalog with 2 `CatalogGroup`s; as Admin, use "+ New Group" on one section and "Attach Existing Group" on another; grant a Curator role to a user via the unified panel; log in as that user and confirm they can act on exactly the section(s) where they hold Curator, see no edit action elsewhere, and (if Admin) see every section for oversight only.

- [ ] **Step 6: Commit** (only if Steps 1-5 required code fixes; otherwise this task produces no commit).

---

## Task 11: Documentation maintenance

**Files:**
- Modify: `CLAUDE.md`
- Modify: `docs/claude/02-project-structures.md`
- Modify: `docs/ADRs/0003-user-authorization.md`
- Modify: `docs/ADRs/0012-catalog-design.md`
- Modify: `docs/ADRs/0020-catalog-curator.md`

Per CLAUDE.md §5 ("update all affected documentation in the same commit or PR") and ADR 0021's own Consequences section, which names exactly which ADRs/sections need amending.

- [ ] **Step 1:** Update `docs/ADRs/0003-user-authorization.md`'s "Access Groups UI" section (§"Access Groups UI", around the existing "My Groups Listing"/"Editing a Group" subsections) to describe the new "+ New Group"/"Attach Existing Group" dual-action panel and inline membership editing, replacing the old single "Add a Group" dropdown description. Bump its `**Updated:**` date line.

- [ ] **Step 2:** Update `docs/ADRs/0012-catalog-design.md` §1 ("CatalogGroup") and §6 ("Access Control") to point at the new collaborator-management mechanism instead of the old `collaborators.html`-dropdown description. Bump its `**Updated:**` date line.

- [ ] **Step 3:** Update `docs/ADRs/0020-catalog-curator.md` — mark §1, §2, §2b, §5, §6 as superseded by ADR 0021 (following this repo's existing convention, seen in ADR 0016's own superseded-section notes, of a parenthetical pointer rather than deleting the historical content outright), while leaving the Curator=level-4/Admin=level-5 renumbering sections intact and unmarked (ADR 0021 doesn't touch them). Bump its `**Updated:**` date line.

- [ ] **Step 4:** Update `CLAUDE.md`'s catalog app bullet and `docs/claude/02-project-structures.md`'s catalog/access bullets to reflect: the deleted Curator views/URLs/template, the new `CatalogCollaboratorCreateView`/`CatalogCollaboratorMemberView`/`CatalogGroupCollaboratorCreateView`/`CatalogGroupCollaboratorMemberView`, the rewritten `partials/collaborators.html` + new `partials/group-membership-panel.html`, and the simplified `CatalogCurationView`.

- [ ] **Step 5: Commit.**

```bash
git add CLAUDE.md docs/claude/02-project-structures.md docs/ADRs/0003-user-authorization.md docs/ADRs/0012-catalog-design.md docs/ADRs/0020-catalog-curator.md
git commit -m "docs: update ADRs and module docs for unified collaborator management"
```
