# Curation Page Access Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the "Manage Collaborators" modal on each section of the catalog Curation
page (`/catalogs/<pk>/curation/`) with an inline, explicit per-section access area, and
reintroduce a real "ungrouped" curator binding scope so the Ungrouped section has a
concrete resource to attach an access group to.

**Architecture:** Add a new `CatalogUngroupedScope` model (one row per `Catalog`, a pure
bindable `ContentType` target, same shape as `CatalogGroup`'s role in the access system).
Extend `pipes/catalog/utils.py`'s curator-scope checks and `CatalogItemCurateView` to
recognize it. Add four new views mirroring the existing `CatalogGroupAccessGroup*`/
`CatalogGroupCollaborator*` views, scoped to `CatalogUngroupedScope`. Change
`CatalogCurationView` to build an `access` dict for a section whenever the viewer is
Admin OR can curate that section (today: Admin only), and only for Ungrouped once a scope
row exists. Replace the modal markup in `catalog-curation.html` with a new partial,
`partials/curation-section-access.html`, that renders one explicit access-group card (or
an empty-state "+ Access Group" button) per section, reusing the existing
`group-membership-panel.html` for the roster.

**Tech Stack:** Django 5 (templates, class-based/function views), HTMX (inline swap, no
modal), Bootstrap 5 (non-modal card/button styling only), existing `pipes.access` RBAC
primitives (`AccessGroup`, `GroupMembership`, `GroupResourceBinding`, `AccessRole`).

**Spec:** `docs/superpowers/specs/2026-11-01-curation-page-access-redesign-design.md`

## Global Constraints

- Scope is `/catalogs/<pk>/curation/` only. No edits to `catalog-detail.html`,
  `catalog-browse.html`, `CatalogDetailView`, or the shared
  `collaborators.html`/`collaborators-unified.html` partials' own rendering — those stay
  exactly as they are and keep serving every other page.
- The catalog-wide `#catalogAccessModal` (right column, this page) is untouched — keep
  its existing "Manage" button + modal exactly as today.
- GET on `CatalogCurationView` must never create an `AccessGroup`, `GroupResourceBinding`,
  or `CatalogUngroupedScope` row (existing guarantee,
  `CatalogCurationViewNoEagerGroupCreationTest`, extended to cover the new model).
- "Remove group" unbinds the `GroupResourceBinding` entirely (not a Curator-only revoke),
  reusing the existing `last_admin_check` guard semantics unchanged.
- Any role can be assigned via the inline roster (not narrowed to Curator-only) —
  consistent with ADR 0021 §6.
- Non-admin curators get read-only visibility (group name + roster) with no mutating
  controls, via the existing `is_admin`-gated template logic already in
  `group-membership-panel.html` — no new gating concept.
- New URL names: `catalog_ungrouped_access_group_add`,
  `catalog_ungrouped_access_group_revoke`, `catalog_ungrouped_access_group_create`,
  `catalog_ungrouped_access_group_member_add`,
  `catalog_ungrouped_access_group_member_remove`,
  `catalog_ungrouped_access_group_member_role_update`.
- Migration file: `pipes/catalog/migrations/0007_catalogungroupedscope.py` (next after
  `0006_promote_ungrouped_curators.py`).
- Run tests via `docker compose exec app python manage.py test <path> --settings pipes.settings.local`.
- **`CatalogGroup`'s existing access/collaborator views are shared between two pages
  after this change**: `catalog-detail.html`'s "Group Collaborators" modal (unchanged,
  renders `partials/collaborators.html`) and `catalog-curation.html`'s new inline section
  (renders `partials/curation-section-access.html`). The same four views
  (`CatalogGroupAccessGroupAddView`/`RevokeView`/`CollaboratorCreateView`/
  `CollaboratorMemberView`) back both call sites, so their HTMX response must render
  whichever shape the *calling page* uses — see Task 6's "render target" fix. The four
  new `CatalogUngroupedScope` views (Task 3) have no legacy caller at all and always
  render the inline shape, no dual-mode needed.

## Review Focus

- **A `CatalogGroup` or Ungrouped section with zero access groups bound**: must render the
  dashed empty-state callout with "+ Access Group", not an empty card or a crash from
  iterating an empty `group_bindings` list.
- **A non-admin, scoped Curator viewing their own section**: must see the group name and
  full roster read-only, with zero mutating controls (no Remove/Add/role-dropdown) and no
  "+ Access Group"/"+ Attach another group" buttons — this is the new `is_admin or
  can_curate` gate, and a bug here would either hide the roster entirely (regressing
  visibility) or leak mutating controls to a non-admin (a privilege-escalation bug).
- **Removing the last Admin-holding group from a section** via the new inline "Remove
  group" button: the existing `last_admin_check` guard must still block it and re-render
  the section with an error, not silently succeed or 500.
- **An ungrouped-scope Curator attempting to curate an item that IS inside a
  `CatalogGroup`**: must still get 403 — the new ungrouped branch in `_can_curate_item`
  must not accidentally widen permission for grouped items.
- **A user whose only grant is via `CatalogUngroupedScope`** must still appear on
  `/catalog/roles/` (`AccessRoleListView`), not silently vanish because that view's
  catalog-role builder never learned about the new content type.

---

## File Structure

- **Create** `pipes/catalog/migrations/0007_catalogungroupedscope.py` — new model's
  migration.
- **Modify** `pipes/catalog/models.py` — add `CatalogUngroupedScope`.
- **Modify** `pipes/catalog/admin.py` — register `CatalogUngroupedScope`.
- **Create** `pipes/catalog/views/CatalogUngroupedAccessGroupAddView.py`,
  `CatalogUngroupedAccessGroupRevokeView.py`,
  `CatalogUngroupedCollaboratorCreateView.py`, `CatalogUngroupedCollaboratorMemberView.py`
  — mirror the `CatalogGroup*` equivalents, scoped to `CatalogUngroupedScope`.
- **Modify** `pipes/catalog/views/__init__.py` — export the four new views.
- **Modify** `pipes/catalog/urls.py` — four new URL patterns + three
  `_catalog_ungrouped_collab_member_*` dispatcher functions (mirroring the existing
  `_catalog_group_collab_member_*` ones).
- **Modify** `pipes/catalog/utils.py` — add `user_can_curate_ungrouped`, update
  `user_can_curate_any_scope`, add `render_catalog_ungrouped_collaborators`.
- **Modify** `pipes/catalog/views/CatalogItemCurateView.py` — `_can_curate_item` gains the
  ungrouped branch.
- **Modify** `pipes/catalog/views/CatalogCurationView.py` — widen section `access` gating
  to `is_admin or can_curate`; add the Ungrouped section's `access` key (only if a
  `CatalogUngroupedScope` row already exists for this catalog).
- **Modify** `pipes/access/utils.py` — `user_is_admin_on_every_binding` gains a
  `CatalogUngroupedScope` branch resolving to its parent Catalog's admin.
- **Modify** `pipes/access/views/AccessGroupDeleteView.py` — `_resource_url` gains a
  `CatalogUngroupedScope` branch linking to `catalog_curation`.
- **Modify** `pipes/access/views/AccessRoleListView.py` — `_build_catalog_roles` gains a
  `CatalogUngroupedScope` branch alongside the existing `CatalogGroup` one.
- **Create** `pipes/access/templates/partials/curation-section-access.html` — new inline
  (no-modal) access-area partial for the Curation page.
- **Modify** `pipes/catalog/templates/catalog-curation.html` — remove the per-section
  modal markup, include the new partial inline per section.
- **Modify** `pipes/access/utils.py` — `render_collaborators_partial` gains an optional
  `template_name` param; `partials/group-membership-panel.html`'s three member-mutating
  forms gain a `render_mode` param controlling an injected `_render` hidden field.
- **Modify** `pipes/catalog/utils.py` — `render_catalog_group_collaborators` gains a
  `template_name=None` passthrough; `render_catalog_ungrouped_collaborators` is updated
  to always pass the new inline template name.
- **Modify** `pipes/catalog/views/CatalogGroupAccessGroupAddView.py`,
  `CatalogGroupAccessGroupRevokeView.py`, `CatalogGroupCollaboratorCreateView.py`,
  `CatalogGroupCollaboratorMemberView.py` — detect `request.POST.get('_render') ==
  'inline'` and pass `template_name` through accordingly, so these shared views keep
  serving `catalog-detail.html`'s modal unchanged while also serving the Curation page's
  inline section correctly.
- **Modify** `pipes/catalog/tests/test_catalog_curator_role.py` — new tests for
  ungrouped-scope curation visibility/permission; new no-eager-creation assertion.
- **Create** `pipes/catalog/tests/test_catalog_ungrouped_access_views.py` — new view
  tests mirroring `test_catalog_collaborator_views.py`'s `CatalogGroup*` coverage.
- **Modify** `pipes/access/tests/test_views.py` — new `AccessRoleListView` catalog-section
  test for the ungrouped scope.
- **Create** `docs/ADRs/0022-catalog-curation-page-inline-access.md`.
- **Modify** `docs/claude/04-adrs-table.md`, `docs/claude/02-project-structures.md`,
  `CLAUDE.md` (per "Documentation" section of the design doc).

---

### Task 1: `CatalogUngroupedScope` model + admin + migration

**Files:**
- Modify: `pipes/catalog/models.py`
- Modify: `pipes/catalog/admin.py`
- Create: `pipes/catalog/migrations/0007_catalogungroupedscope.py`
- Test: `pipes/catalog/tests/test_catalog_ungrouped_access_views.py` (new file)

**Interfaces:**
- Produces: `CatalogUngroupedScope` model with `catalog = OneToOneField(Catalog,
  on_delete=CASCADE, related_name='ungrouped_scope')`, `Meta.db_table =
  'pipes_catalog_ungrouped_scopes'`, `__str__` returning `f"{self.catalog.name} /
  Ungrouped"`. Accessed elsewhere as `catalog.ungrouped_scope` (raises
  `CatalogUngroupedScope.DoesNotExist` if absent — callers must catch or use
  `getattr(catalog, 'ungrouped_scope', None)`).

- [ ] **Step 1: Write the failing test**

```python
# pipes/catalog/tests/test_catalog_ungrouped_access_views.py
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogUngroupedScope


class CatalogUngroupedScopeModelTest(TestCase):
    def test_one_scope_per_catalog_and_str(self):
        catalog = Catalog.objects.create(name='Cat Z')
        scope = CatalogUngroupedScope.objects.create(catalog=catalog)
        self.assertEqual(str(scope), 'Cat Z / Ungrouped')
        self.assertEqual(catalog.ungrouped_scope, scope)

    def test_second_scope_for_same_catalog_rejected(self):
        catalog = Catalog.objects.create(name='Cat Y')
        CatalogUngroupedScope.objects.create(catalog=catalog)
        with self.assertRaises(Exception):
            CatalogUngroupedScope.objects.create(catalog=catalog)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_ungrouped_access_views --settings pipes.settings.local`
Expected: FAIL with `ImportError`/`AttributeError` — `CatalogUngroupedScope` does not exist yet.

- [ ] **Step 3: Add `CatalogUngroupedScope` to `pipes/catalog/models.py`**

Add after `CatalogGroup`:

```python
class CatalogUngroupedScope(models.Model):
    catalog = models.OneToOneField(
        Catalog,
        on_delete=models.CASCADE,
        related_name='ungrouped_scope',
        verbose_name='Catalog',
    )

    class Meta:
        verbose_name = 'Catalog Ungrouped Scope'
        verbose_name_plural = 'Catalog Ungrouped Scopes'
        db_table = 'pipes_catalog_ungrouped_scopes'

    def __str__(self):
        return f"{self.catalog.name} / Ungrouped"
```

- [ ] **Step 4: Register in `pipes/catalog/admin.py`**

Add:

```python
from .models import CatalogItem, Catalog, CatalogGroup, CatalogUngroupedScope

@admin.register(CatalogUngroupedScope)
class CatalogUngroupedScopeAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog']
    list_filter = ['catalog']
```

- [ ] **Step 5: Generate the migration**

Run: `docker compose exec app python manage.py makemigrations catalog --settings pipes.settings.local`
Expected: creates `pipes/catalog/migrations/0007_catalogungroupedscope.py` depending on
`0006_promote_ungrouped_curators`.

- [ ] **Step 6: Run test to verify it passes**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_ungrouped_access_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/admin.py pipes/catalog/migrations/0007_catalogungroupedscope.py pipes/catalog/tests/test_catalog_ungrouped_access_views.py
git commit -m "feat: add CatalogUngroupedScope model"
```

---

### Task 2: Permission checks — `user_can_curate_ungrouped` + `_can_curate_item`

**Files:**
- Modify: `pipes/catalog/utils.py`
- Modify: `pipes/catalog/views/CatalogItemCurateView.py`
- Test: `pipes/catalog/tests/test_catalog_curator_role.py`

**Interfaces:**
- Consumes: `CatalogUngroupedScope` (Task 1).
- Produces: `user_can_curate_ungrouped(user, catalog) -> bool` in
  `pipes/catalog/utils.py` — superuser bypass, False if unauthenticated, else: does the
  catalog have an `ungrouped_scope` row, and if so, does the user hold a
  `GroupMembership(role__name='Curator')` in a group `GroupResourceBinding`-bound to that
  scope row? `user_can_curate_any_scope(user, catalog)` now also returns True if this is
  True. `CatalogItemCurateView._can_curate_item` consults this for items in no
  `CatalogGroup`.

- [ ] **Step 1: Write the failing tests**

Add to `pipes/catalog/tests/test_catalog_curator_role.py`, near `UserCanCurateGroupTest`:

```python
class UserCanCurateUngroupedTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogUngroupedScope

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.user = User.objects.create_user(username='ucurator', password='pass')
        self.catalog = make_catalog('Cat U')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)

    def test_false_when_no_scope_row_exists(self):
        from pipes.catalog.models import CatalogUngroupedScope
        from pipes.catalog.utils import user_can_curate_ungrouped

        other_catalog = make_catalog('Cat U2')
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=other_catalog).exists())
        self.assertFalse(user_can_curate_ungrouped(self.user, other_catalog))

    def test_true_for_curator_membership_bound_to_scope(self):
        from pipes.catalog.utils import user_can_curate_ungrouped

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Ungrouped Reviewers')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_ungrouped(self.user, self.catalog))

    def test_admin_role_alone_does_not_satisfy(self):
        from pipes.catalog.utils import user_can_curate_ungrouped

        admin_role = AccessRole.objects.get(name='Admin')
        group = AccessGroup.objects.create(name='Ungrouped Admins')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=admin_role)
        self.assertFalse(user_can_curate_ungrouped(self.user, self.catalog))

    def test_user_can_curate_any_scope_true_via_ungrouped(self):
        from pipes.catalog.utils import user_can_curate_any_scope

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Ungrouped Reviewers 2')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))
```

Add to `CatalogItemCurateViewScopedTest` (same file):

```python
    def test_ungrouped_scope_curator_can_curate_ungrouped_item(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugcurator', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UG Reviewers')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        url = reverse('catalog_item_curate', args=[self.catalog.pk, self.ungrouped_item.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_ungrouped_scope_curator_gets_403_on_grouped_item(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugcurator2', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UG Reviewers 2')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        url = reverse('catalog_item_curate', args=[self.catalog.pk, self.item_a.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)
```

Check the exact fixture attribute names (`self.catalog`, `self.ungrouped_item`,
`self.item_a`) against `CatalogItemCurateViewScopedTest.setUp` before adding — reuse
whatever that class's `setUp` already defines for an ungrouped item and a grouped item.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role --settings pipes.settings.local`
Expected: FAIL — `user_can_curate_ungrouped` not defined; grouped-item/ungrouped-item curate tests 403/404 as appropriate for missing permission branch.

- [ ] **Step 3: Implement `user_can_curate_ungrouped` in `pipes/catalog/utils.py`**

Add near `user_can_curate_group`:

```python
def user_can_curate_ungrouped(user, catalog):
    """Same shape as user_can_curate_group, scoped to this catalog's
    CatalogUngroupedScope row (if one exists — a catalog with no scope row
    has nothing bound, so nobody is ungrouped-scope curator yet). Does NOT
    fall back to catalog-wide curator status."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    from pipes.access.models import GroupMembership
    from pipes.catalog.models import CatalogUngroupedScope
    scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
    if scope is None:
        return False
    ct_scope = ContentType.objects.get_for_model(CatalogUngroupedScope)
    return GroupMembership.objects.filter(
        user=user,
        role__name='Curator',
        group__resource_bindings__content_type=ct_scope,
        group__resource_bindings__object_id=scope.pk,
    ).exists()
```

Update `user_can_curate_any_scope`:

```python
def user_can_curate_any_scope(user, catalog):
    if user_can_curate(user, catalog):
        return True
    if user_can_curate_ungrouped(user, catalog):
        return True
    return any(
        user_can_curate_group(user, cg) for cg in CatalogGroup.objects.filter(catalog=catalog)
    )
```

- [ ] **Step 4: Update `CatalogItemCurateView._can_curate_item`**

In `pipes/catalog/views/CatalogItemCurateView.py`:

```python
    def _can_curate_item(self, user, catalog, item):
        if user_can_curate(user, catalog):
            return True
        item_groups = list(item.catalog_groups.filter(catalog=catalog))
        if item_groups:
            return any(user_can_curate_group(user, cg) for cg in item_groups)
        return user_can_curate_ungrouped(user, catalog)
```

Add `user_can_curate_ungrouped` to the import line from `pipes.catalog.utils`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/utils.py pipes/catalog/views/CatalogItemCurateView.py pipes/catalog/tests/test_catalog_curator_role.py
git commit -m "feat: recognize CatalogUngroupedScope in curator permission checks"
```

---

### Task 3: Four new ungrouped-scope access views + URLs

**Files:**
- Create: `pipes/catalog/views/CatalogUngroupedAccessGroupAddView.py`
- Create: `pipes/catalog/views/CatalogUngroupedAccessGroupRevokeView.py`
- Create: `pipes/catalog/views/CatalogUngroupedCollaboratorCreateView.py`
- Create: `pipes/catalog/views/CatalogUngroupedCollaboratorMemberView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/utils.py` (add `render_catalog_ungrouped_collaborators`)
- Test: `pipes/catalog/tests/test_catalog_ungrouped_access_views.py`

**Interfaces:**
- Consumes: `CatalogUngroupedScope` (Task 1); `user_has_role_on_object`,
  `user_is_group_member`, `user_is_admin_on_every_binding`, `render_collaborators_partial`,
  `add_group_member`, `remove_group_member`, `update_group_member_role`,
  `create_and_bind_group`, `last_admin_check` (all existing, `pipes/access/utils.py`).
- Produces: `render_catalog_ungrouped_collaborators(request, catalog, error=None)` in
  `pipes/catalog/utils.py` — get-or-creates `catalog.ungrouped_scope`, then calls
  `render_collaborators_partial` with the six new URL names (admin resolved against the
  catalog, same as `render_catalog_group_collaborators`'s inherited-admin pattern).
  URL names: `catalog_ungrouped_access_group_add`, `_revoke`, `_create`,
  `_member_add`, `_member_remove`, `_member_role_update`. Paths under
  `/catalogs/<int:pk>/ungrouped/access/...` (no `cgid` segment — one scope per catalog).

- [ ] **Step 1: Write the failing tests**

Create `pipes/catalog/tests/test_catalog_ungrouped_access_views.py` content (mirror
`test_catalog_collaborator_views.py`'s `CatalogGroupCollaboratorCreateViewTest`/
`CatalogGroupCollaboratorMemberViewTest`, swapping `CatalogGroup`+`cgid` for
`CatalogUngroupedScope` with no extra path segment):

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogUngroupedScope


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


class CatalogUngroupedAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin', password='pass')
        self.other = User.objects.create_user(username='uother', password='pass')
        self.catalog = make_catalog('Cat', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.group = AccessGroup.objects.create(name='MyGroup')
        GroupMembership.objects.create(user=self.admin, group=self.group, role=make_role('Admin', 5))
        self.url = reverse('catalog_ungrouped_access_group_add', args=[self.catalog.pk])

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)

    def test_admin_attach_creates_scope_row_and_binding(self):
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        scope = CatalogUngroupedScope.objects.get(catalog=self.catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=scope.pk).exists()
        )

    def test_attach_group_you_do_not_belong_to_is_rejected(self):
        unrelated_group = AccessGroup.objects.create(name='Unrelated')
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'group_id': unrelated_group.pk})
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        scope = CatalogUngroupedScope.objects.filter(catalog=self.catalog).first()
        if scope is not None:
            self.assertFalse(
                GroupResourceBinding.objects.filter(group=unrelated_group, content_type=ct, object_id=scope.pk).exists()
            )


class CatalogUngroupedAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin2', password='pass')
        self.catalog = make_catalog('Cat2', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = AccessGroup.objects.create(name='RevokeGroup')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.url = reverse('catalog_ungrouped_access_group_revoke', args=[self.catalog.pk, self.group.pk])

    def test_admin_can_revoke(self):
        self.client.force_login(self.admin)
        self.client.post(self.url)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertFalse(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=self.scope.pk).exists()
        )

    def test_revoke_blocked_when_group_is_catalogs_only_admin_binding(self):
        """Mirrors CatalogAccessGroupRevokeView's existing last_admin_check guard
        (pipes/catalog/views/CatalogAccessGroupRevokeView.py) — a CatalogUngroupedScope
        has no own-admin concept, but the group it's attached to may ALSO be bound
        directly to the Catalog as that catalog's only Admin-holding group; revoking
        it from the Catalog itself must stay blocked. This test targets the
        *catalog-level* revoke view (already existing), not the new ungrouped one,
        to prove the new scope doesn't bypass that unrelated guard — the ungrouped
        revoke view itself has no own-admin concept to protect, so it never calls
        last_admin_check at all (same as CatalogGroupAccessGroupRevokeView today)."""
        admin_role = make_role('Admin', 5)
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct_catalog, object_id=self.catalog.pk)
        GroupMembership.objects.create(user=self.admin, group=self.group, role=admin_role)
        UserResourceBinding.objects.filter(user=self.admin, content_type=ct_catalog, object_id=self.catalog.pk).delete()

        catalog_revoke_url = reverse('catalog_access_group_revoke', args=[self.catalog.pk, self.group.pk])
        self.client.force_login(self.admin)
        response = self.client.post(catalog_revoke_url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct_catalog, object_id=self.catalog.pk).exists()
        )

    def test_revoke_from_ungrouped_scope_itself_has_no_admin_concept_to_block(self):
        """The CatalogUngroupedScope binding itself is never last-admin-checked
        (same as CatalogGroupAccessGroupRevokeView — see pipes/catalog/views/
        CatalogGroupAccessGroupRevokeView.py, which calls no last_admin_check at
        all) — removing this binding always succeeds regardless of the group's
        role here, since a CatalogUngroupedScope has no own-admin coverage to
        protect."""
        self.client.force_login(self.admin)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertFalse(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=self.scope.pk).exists()
        )


class CatalogUngroupedCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin3', password='pass')
        self.catalog = make_catalog('Cat3', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.url = reverse('catalog_ungrouped_access_group_create', args=[self.catalog.pk])

    def test_admin_create_and_attach_new_group(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'name': 'New UG Group'})
        group = AccessGroup.objects.get(name='New UG Group')
        scope = CatalogUngroupedScope.objects.get(catalog=self.catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=scope.pk).exists()
        )


class CatalogUngroupedCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin4', password='pass')
        self.member = User.objects.create_user(username='umember', password='pass')
        self.catalog = make_catalog('Cat4', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = AccessGroup.objects.create(name='MemberGroup')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.contributor_role = make_role('Contributor', 2)
        self.add_url = reverse('catalog_ungrouped_access_group_member_add', args=[self.catalog.pk, self.group.pk])

    def test_admin_can_add_member_without_being_group_member(self):
        self.assertFalse(GroupMembership.objects.filter(group=self.group, user=self.admin).exists())
        self.client.force_login(self.admin)
        self.client.post(self.add_url, {'user_id': self.member.pk, 'role_id': self.contributor_role.pk})
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.member, role=self.contributor_role).exists()
        )
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_ungrouped_access_views --settings pipes.settings.local`
Expected: FAIL — `NoReverseMatch` (URL names don't exist yet).

- [ ] **Step 3: Implement `render_catalog_ungrouped_collaborators` in `pipes/catalog/utils.py`**

```python
def render_catalog_ungrouped_collaborators(request, catalog, error=None):
    """Re-render a Catalog's Ungrouped-scope Collaborators panel. Lazily
    get-or-creates the CatalogUngroupedScope row — called only from mutating
    (POST) paths, never from the GET curation page."""
    from pipes.access.utils import render_collaborators_partial, user_has_role_on_object
    from pipes.catalog.models import CatalogUngroupedScope

    scope, _ = CatalogUngroupedScope.objects.get_or_create(catalog=catalog)
    is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
    return render_collaborators_partial(
        request, scope, 'catalog_ungrouped_access_group_add', 'catalog_ungrouped_access_group_revoke',
        error=error,
        add_url_prefix_args=[catalog.pk],
        revoke_url_prefix_args=[catalog.pk],
        create_url_name='catalog_ungrouped_access_group_create',
        member_add_url_name='catalog_ungrouped_access_group_member_add',
        member_remove_url_name='catalog_ungrouped_access_group_member_remove',
        member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
        is_admin_override=is_admin,
    )
```

Check `render_collaborators_partial`'s exact signature/kwargs in `pipes/access/utils.py`
before writing this — match it exactly (it's used identically by
`render_catalog_group_collaborators` already in this file; copy that call shape).

- [ ] **Step 4: Implement the four views**

`pipes/catalog/views/CatalogUngroupedAccessGroupAddView.py` — copy
`CatalogGroupAccessGroupAddView.py`'s body, replacing `CatalogGroup`/`cgid`-lookup with
`catalog = get_object_or_404(Catalog, pk=pk)`, admin check
`user_has_role_on_object(request.user, catalog, min_level=5)`, group binding against
`CatalogUngroupedScope` (get-or-create it here, then bind), and
`render_catalog_ungrouped_collaborators` for every return.

`pipes/catalog/views/CatalogUngroupedAccessGroupRevokeView.py` — same pattern as
`CatalogGroupAccessGroupRevokeView.py`, resolving the scope via
`CatalogUngroupedScope.objects.filter(catalog=catalog).first()` (404 if absent — nothing
to revoke if no scope row exists). Like `CatalogGroupAccessGroupRevokeView`, this view
calls no `last_admin_check` at all — a `CatalogUngroupedScope` has no own-admin concept
to protect, so removing a binding from it always succeeds. (The existing
`last_admin_check` guard on *`CatalogAccessGroupRevokeView`*, for revoking a group
directly from the Catalog itself, is untouched and keeps protecting the Catalog's own
Admin coverage regardless of what else that group is bound to.)

`pipes/catalog/views/CatalogUngroupedCollaboratorCreateView.py` — same pattern as
`CatalogGroupCollaboratorCreateView.py`, get-or-creating the scope row before
`create_and_bind_group(request.user, scope, name, description=...)`.

`pipes/catalog/views/CatalogUngroupedCollaboratorMemberView.py` — same pattern as
`CatalogGroupCollaboratorMemberView.py`'s `_get_catalog_group_and_group` /
`post_add_member` / `post_remove_member` / `post_update_role`, with `_get_catalog_group_and_group`
renamed `_get_scope_and_group`, resolving `CatalogUngroupedScope.objects.filter(catalog=catalog).first()`
(404 if absent), admin check against the catalog directly (no `.catalog` traversal needed —
it already *is* the catalog-scoped object), and `user_is_admin_on_every_binding(request.user,
group, excluding_resource=scope)`.

- [ ] **Step 5: Wire exports and URLs**

`pipes/catalog/views/__init__.py` — add:
```python
from .CatalogUngroupedAccessGroupAddView import CatalogUngroupedAccessGroupAddView
from .CatalogUngroupedAccessGroupRevokeView import CatalogUngroupedAccessGroupRevokeView
from .CatalogUngroupedCollaboratorCreateView import CatalogUngroupedCollaboratorCreateView
from .CatalogUngroupedCollaboratorMemberView import CatalogUngroupedCollaboratorMemberView
```

`pipes/catalog/urls.py` — add three dispatcher functions mirroring
`_catalog_group_collab_member_add/_remove/_role`:

```python
@login_required
def _catalog_ungrouped_collab_member_add(request, pk, gid):
    return CatalogUngroupedCollaboratorMemberView().post_add_member(request, pk, gid)


@login_required
def _catalog_ungrouped_collab_member_remove(request, pk, gid, uid):
    return CatalogUngroupedCollaboratorMemberView().post_remove_member(request, pk, gid, uid)


@login_required
def _catalog_ungrouped_collab_member_role(request, pk, gid, uid):
    return CatalogUngroupedCollaboratorMemberView().post_update_role(request, pk, gid, uid)
```

And URL patterns, placed right after the existing `catalog_group_access_group_*` block:

```python
path('catalogs/<int:pk>/ungrouped/access/add/', CatalogUngroupedAccessGroupAddView.as_view(), name='catalog_ungrouped_access_group_add'),
path('catalogs/<int:pk>/ungrouped/access/<int:gid>/revoke/', CatalogUngroupedAccessGroupRevokeView.as_view(), name='catalog_ungrouped_access_group_revoke'),
path('catalogs/<int:pk>/ungrouped/access/create/', CatalogUngroupedCollaboratorCreateView.as_view(), name='catalog_ungrouped_access_group_create'),
path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/add/', _catalog_ungrouped_collab_member_add, name='catalog_ungrouped_access_group_member_add'),
path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/<int:uid>/remove/', _catalog_ungrouped_collab_member_remove, name='catalog_ungrouped_access_group_member_remove'),
path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/<int:uid>/role/', _catalog_ungrouped_collab_member_role, name='catalog_ungrouped_access_group_member_role_update'),
```

Add the four new view classes to the `from .views import (...)` block too.

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_ungrouped_access_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/views/CatalogUngrouped*.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/utils.py pipes/catalog/tests/test_catalog_ungrouped_access_views.py
git commit -m "feat: add ungrouped-scope collaborator management views"
```

---

### Task 4: `AccessGroupDeleteView`, `user_is_admin_on_every_binding`, `AccessRoleListView` — recognize `CatalogUngroupedScope`

**Files:**
- Modify: `pipes/access/utils.py`
- Modify: `pipes/access/views/AccessGroupDeleteView.py`
- Modify: `pipes/access/views/AccessRoleListView.py`
- Test: `pipes/access/tests/test_views.py`

**Interfaces:**
- Consumes: `CatalogUngroupedScope` (Task 1).
- Produces: `user_is_admin_on_every_binding` resolves a `CatalogUngroupedScope` binding to
  its parent `.catalog` for the admin check (mirrors the existing `CatalogGroup` branch).
  `AccessGroupDeleteView._resource_url` resolves a `CatalogUngroupedScope` to
  `reverse('catalog_curation', args=[resource.catalog_id])`. `AccessRoleListView`'s
  catalog section includes rows sourced from `CatalogUngroupedScope` bindings, with
  `catalog_group=None` (reusing the existing flat-row shape — there's no dedicated column
  for "ungrouped", so it renders as a `catalog_group=None` row distinct from the catalog
  URB-row by having its own `group`/`role`).

- [ ] **Step 1: Write the failing tests**

Add to `pipes/access/tests/test_views.py`, near the existing `AccessGroupDeleteViewTest`
class:

```python
    def test_delete_blocked_lists_bound_ungrouped_scope_linked_to_curation_page(self):
        from pipes.catalog.models import CatalogUngroupedScope

        catalog = Catalog.objects.create(name='Cat UG', created_by=self.user)
        scope = CatalogUngroupedScope.objects.create(catalog=catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=scope.pk)
        self.client.force_login(self.user)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)
        bound = response.context['bound_resources']
        self.assertEqual(len(bound), 1)
        self.assertEqual(bound[0]['url'], reverse('catalog_curation', args=[catalog.pk]))
```

Check `AccessGroupDeleteViewTest.setUp`'s exact fixture names (`self.user`, `self.group`,
URL name `access_group_delete`) before adding — reuse what that class already defines.

Add to `AccessRoleListViewTest`-adjacent catalog coverage (new test class, since no
catalog-section tests exist yet in this file):

```python
class AccessRoleListViewCatalogUngroupedTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import Catalog, CatalogUngroupedScope

        self.curator_role = make_role('Curator', 4)
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='cruser', password='pass')
        self.catalog = Catalog.objects.create(name='Cat Roles UG')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = make_group('UGRolesGroup', self.user, self.curator_role)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.client.force_login(self.user)

    def test_ungrouped_scope_grant_appears_in_catalog_roles(self):
        response = self.client.get(reverse('catalog_access_role_list'))
        groups = response.context['catalog_role_groups']
        self.assertEqual(len(groups), 1)
        role_names = {row['role'].name for row in groups[0]['rows']}
        self.assertIn('Curator', role_names)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_views --settings pipes.settings.local`
Expected: FAIL — delete-blocked test gets an unresolved/None `url`; catalog-roles test
gets `len(groups) == 0`.

- [ ] **Step 3: Update `user_is_admin_on_every_binding` in `pipes/access/utils.py`**

In the loop over `GroupResourceBinding.objects.filter(group=group)...`, add a branch
alongside the existing `isinstance(resource, CatalogGroup)` check:

```python
        from pipes.catalog.models import CatalogGroup, CatalogUngroupedScope
        ...
        if isinstance(resource, CatalogGroup):
            resource = resource.catalog
        elif isinstance(resource, CatalogUngroupedScope):
            resource = resource.catalog
```

- [ ] **Step 4: Update `AccessGroupDeleteView._resource_url` in `pipes/access/views/AccessGroupDeleteView.py`**

```python
from pipes.catalog.models import Catalog, CatalogGroup, CatalogUngroupedScope

def _resource_url(resource):
    if isinstance(resource, Catalog):
        return reverse('catalog_detail', args=[resource.pk])
    if isinstance(resource, CatalogGroup):
        return reverse('catalog_detail', args=[resource.catalog_id])
    if isinstance(resource, CatalogUngroupedScope):
        return reverse('catalog_curation', args=[resource.catalog_id])
    return None
```

- [ ] **Step 5: Update `AccessRoleListView._build_catalog_roles` in `pipes/access/views/AccessRoleListView.py`**

Add `CatalogUngroupedScope` alongside every existing `CatalogGroup` lookup in this
method: import it, compute `ct_ungrouped = ContentType.objects.get_for_model(CatalogUngroupedScope)`,
collect `ungrouped_bindings` the same way `catgroup_bindings` is collected (filtered by
`group__memberships__user=user, content_type=ct_ungrouped`), map each binding's
`object_id` (a `CatalogUngroupedScope` pk) to its `catalog_id` via a bulk
`CatalogUngroupedScope.objects.filter(pk__in=...)` query (mirroring how `catgroup_ids` is
resolved to `extra_catalog_ids`), fold those catalog ids into `grb_catalog_ids`, include
`ungrouped_bindings`' group ids in `all_group_ids`, and in the per-catalog row-building
loop append one `{'catalog_group': None, 'group': b.group, 'role':
membership_role.get(b.group_id)}` row per ungrouped binding for that catalog (parallel to
the existing "Direct catalog-level access groups" block — ungrouped-scope rows are
distinguishable from that block only by which `GroupResourceBinding` produced them, both
render with `catalog_group=None`, which is fine since the UI's "Catalog Group" column
already shows "—" for both and the point is just that this user's grant surfaces
somewhere in the table).

Also handle the superuser branch: no change needed there since superusers already see
every catalog with an implicit Admin row regardless of binding type.

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pipes/access/utils.py pipes/access/views/AccessGroupDeleteView.py pipes/access/views/AccessRoleListView.py pipes/access/tests/test_views.py
git commit -m "feat: recognize CatalogUngroupedScope in access-group delete/role-list views"
```

---

### Task 5: `CatalogCurationView` — widen `access` gating, add Ungrouped section's `access` key

**Files:**
- Modify: `pipes/catalog/views/CatalogCurationView.py`
- Test: `pipes/catalog/tests/test_catalog_curator_role.py`

**Interfaces:**
- Consumes: `collaborators_context` (existing, `pipes/access/utils.py`);
  `CatalogUngroupedScope` (Task 1); the six `catalog_ungrouped_access_group_*` URL names
  (Task 3).
- Produces: each section dict in `sections` (both `kind='group'` and `kind='ungrouped'`)
  carries an `access` key whenever `is_admin or section['can_curate']` is true AND (for
  `kind='ungrouped'`) a `CatalogUngroupedScope` row already exists for this catalog.
  `access['is_admin']` reflects whether *this viewer* is Catalog Admin (independent of
  why `access` was built), exactly as `collaborators_context` already sets it.

- [ ] **Step 1: Write the failing tests**

Add to `pipes/catalog/tests/test_catalog_curator_role.py`:

```python
class CatalogGroupScopedCurationNonAdminAccessTest(TestCase):
    """A scoped (non-admin) curator must see their section's access dict
    read-only (group name + roster), not just can_curate — the GET view
    must widen its access-building gate from is_admin-only to
    is_admin-or-can_curate."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='nadmin', password='pass')
        self.group_curator = User.objects.create_user(username='ncurator', password='pass')
        self.catalog = make_catalog('Cat N', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group N')

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group N Reviewers')
        bind_group_to_catalog_group(group, self.catalog_group)
        GroupMembership.objects.create(user=self.group_curator, group=group, role=curator_role)

        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_non_admin_curator_sees_own_section_access_readonly(self):
        self.client.force_login(self.group_curator)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertIn('access', sections['Group N'])
        self.assertFalse(sections['Group N']['access']['is_admin'])
        self.assertEqual(len(sections['Group N']['access']['group_bindings']), 1)


class CatalogUngroupedScopeCurationViewTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogUngroupedScope

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='uvadmin', password='pass')
        self.catalog = make_catalog('Cat UV', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_no_access_key_when_no_scope_row_exists(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertNotIn('access', section)

    def test_access_key_present_once_scope_row_and_binding_exist(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UV Reviewers')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=self.admin_user, group=group, role=curator_role)

        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertIn('access', section)
        self.assertTrue(section['access']['is_admin'])
        self.assertEqual(len(section['access']['group_bindings']), 1)

    def test_non_admin_ungrouped_curator_sees_section_readonly(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='uvcurator', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UV Reviewers 2')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertTrue(section['can_curate'])
        self.assertIn('access', section)
        self.assertFalse(section['access']['is_admin'])
```

Also update `CatalogCurationViewNoEagerGroupCreationTest` — add:

```python
    def test_viewing_page_as_admin_creates_no_ungrouped_scope(self):
        from pipes.catalog.models import CatalogUngroupedScope

        before = CatalogUngroupedScope.objects.count()
        self.client.force_login(self.admin_user)
        self.client.get(self.url)
        self.assertEqual(CatalogUngroupedScope.objects.count(), before)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role --settings pipes.settings.local`
Expected: FAIL — non-admin curator's section has no `access` key yet; ungrouped section
never carries `access` regardless of scope row.

- [ ] **Step 3: Implement in `pipes/catalog/views/CatalogCurationView.py`**

Change the per-`CatalogGroup` loop's gate from `if is_admin:` to `if is_admin or
can_curate:` when building `section['access']`.

Replace the Ungrouped section block:

```python
        # Ungrouped items are curatable only by a catalog-wide Curator or an
        # ungrouped-scope Curator (the dedicated CatalogUngroupedScope binding).
        ungrouped_can_curate = is_catalog_curator or user_can_curate_ungrouped(user, catalog)
        ungrouped_visible = is_admin or ungrouped_can_curate
        if ungrouped_visible:
            ungrouped_ids = [i for i in curation_items_by_item_id if i not in grouped_item_ids]
            section = {
                'kind': 'ungrouped',
                'catalog_group': None,
                'label': 'Ungrouped Items',
                'can_curate': ungrouped_can_curate,
                'curation_items': [curation_items_by_item_id[i] for i in ungrouped_ids],
            }
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            if ungrouped_scope is not None and (is_admin or ungrouped_can_curate):
                section['access'] = collaborators_context(
                    request, ungrouped_scope,
                    add_url_name='catalog_ungrouped_access_group_add',
                    revoke_url_name='catalog_ungrouped_access_group_revoke',
                    create_url_name='catalog_ungrouped_access_group_create',
                    member_add_url_name='catalog_ungrouped_access_group_member_add',
                    member_remove_url_name='catalog_ungrouped_access_group_member_remove',
                    member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
                    add_url_prefix_args=[catalog.pk],
                    revoke_url_prefix_args=[catalog.pk],
                )
                section['access']['is_admin'] = is_admin
            sections.append(section)
```

Add `user_can_curate_ungrouped` to the import from `pipes.catalog.utils`, and
`CatalogUngroupedScope` to the import from `pipes.catalog.models`.

`collaborators_context`'s own `is_admin` computation
(`user_has_role_on_object(request.user, resource, min_level=5)`) checks the role on the
resource passed in directly — for a `CatalogGroup` or `CatalogUngroupedScope`, which have
no own-admin bindings, this would always be `False` if left unoverridden.
`CatalogCurationView` already works around this for the `CatalogGroup` section by
explicitly overwriting `section['access']['is_admin'] = is_admin` (the catalog-level
value) right after the `collaborators_context` call — do the exact same override for the
Ungrouped section, as already shown in the code block above. No change to
`collaborators_context` itself is needed.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Run the full catalog test suite to check for regressions**

Run: `docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local`
Expected: PASS (no prior test broken by the widened gate or the Ungrouped section's new
`access` key — the two previously-passing "no access key" assertions identified in the
design doc as unaffected should still pass since their fixtures never create a scope
row).

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogCurationView.py pipes/catalog/tests/test_catalog_curator_role.py
git commit -m "feat: show read-only section access to scoped curators; add ungrouped section access"
```

---

### Task 6: Inline access-area template — replace the per-section modal

**The shared-view rendering problem.** `CatalogGroupAccessGroupAddView`/`RevokeView`/
`CollaboratorCreateView`/`CollaboratorMemberView` (used by Task 5's `CatalogGroup`
sections) are the *same* views `catalog-detail.html`'s "Group Collaborators" modal already
posts to, and they always re-render via `render_catalog_group_collaborators` →
`render_collaborators_partial` → the hardcoded template name `'partials/collaborators.html'`
(which dispatches to `collaborators-unified.html`, the modal shape). If this plan's new
inline forms posted to those same views unmodified, the very first "Remove group" or "Add
member" click on the Curation page would swap the section's markup back into the old
modal-styled panel, discarding the redesign after one interaction.

**Fix:** give `render_collaborators_partial` an optional `template_name` parameter
(default `'partials/collaborators.html'`, preserving every existing caller's behavior
unchanged), thread it through `render_catalog_group_collaborators` as an optional
`template_name=None` passthrough, and have the inline form's own `_render` hidden field
tell the four `CatalogGroup*` POST views which to pass: when
`request.POST.get('_render') == 'inline'`, pass
`template_name='partials/curation-section-access.html'`; otherwise omit it (default
behavior, unchanged, serving `catalog-detail.html`'s modal). The four new
`CatalogUngroupedScope` views (Task 3) have no legacy caller at all, so
`render_catalog_ungrouped_collaborators` is simply updated in this task to always pass
`template_name='partials/curation-section-access.html'` unconditionally — no `_render`
marker needed there.

**The context-shape problem — already solved by the existing include pattern.**
`collaborators_context()` returns a flat dict (`group_bindings`, `collab_add_url`,
`is_admin`, …). `catalog-curation.html` *already* passes this flat shape into
`partials/collaborators.html` today via explicit `with` kwargs (see the current file's
per-section modal body: `{% include "partials/collaborators.html" with
group_bindings=section.access.group_bindings user_groups=section.access.user_groups
is_admin=section.access.is_admin collab_add_url=section.access.collab_add_url
collab_create_url=section.access.collab_create_url roles=section.access.roles
catalog_wide_curators=section.access.catalog_wide_curators resource=section.catalog_group
only %}`). The new partial keeps that exact same convention — flat variable names
(`group_bindings`, `is_admin`, `collab_add_url`, `collab_create_url`, `user_groups`,
`roles`, `catalog_wide_curators`, `error`), not nested under `access.*` — so it works
identically whether reached via this same explicit `with`-kwargs include, or via direct
`render()` from `render_collaborators_partial` (whose ctx is that same flat dict at the
top level already).

**Files:**
- Create: `pipes/access/templates/partials/curation-section-access.html`
- Modify: `pipes/catalog/templates/catalog-curation.html`
- Modify: `pipes/access/utils.py` (`render_collaborators_partial` gains `template_name`)
- Modify: `pipes/catalog/utils.py` (`render_catalog_group_collaborators` gains
  `template_name=None` passthrough; `render_catalog_ungrouped_collaborators`, created in
  Task 3, is updated to always pass the new template name)
- Modify: `pipes/catalog/views/CatalogGroupAccessGroupAddView.py`,
  `CatalogGroupAccessGroupRevokeView.py`, `CatalogGroupCollaboratorCreateView.py`,
  `CatalogGroupCollaboratorMemberView.py` — read `request.POST.get('_render')` and pass
  `template_name` through when it equals `'inline'`
- Test: new template-rendering assertions, placed in
  `pipes/catalog/tests/test_catalog_curator_role.py`

**Interfaces:**
- Consumes: a section's `access` dict exactly as produced by `collaborators_context`
  (Task 5) — `group_bindings`, `collab_add_url`, `collab_create_url`, `user_groups`,
  `roles`, `is_admin`, and (for a `CatalogGroup` section only) `catalog_wide_curators`.
  Each `group_bindings` entry carries `.revoke_url`, `.members`, `.member_add_url` (set by
  `collaborators_context` when the matching URL-name kwargs were passed — already true
  for both `CatalogGroup` and the new Ungrouped call in Task 5).
- Produces: `partials/curation-section-access.html`, taking the same flat variable names
  `partials/collaborators.html`/`collaborators-unified.html` already take
  (`group_bindings`, `is_admin`, `collab_add_url`, `collab_create_url`, `user_groups`,
  `roles`, `catalog_wide_curators`, `error`), rendering inside a `<div
  class="collaborators-panel">` root so every inner form's `hx-target="closest
  .collaborators-panel"` resolves to itself. Every mutating form inside this partial
  includes `<input type="hidden" name="_render" value="inline">` so the shared
  `CatalogGroup*` views render this shape back on their response.

- [ ] **Step 1: Write the failing tests**

Add to `pipes/catalog/tests/test_catalog_curator_role.py` (reusing
`CatalogCurationViewTest`'s or a similar admin-with-one-item-no-group fixture — adapt to
whichever class already sets up a single `CatalogGroup` section with no groups bound,
otherwise build a small standalone class):

```python
class CatalogCurationSectionTemplateTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='tadmin', password='pass')
        self.catalog = make_catalog('Cat T', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group T')
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_no_modal_markup_remains(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertNotIn('sectionAccessModal', html)
        self.assertNotIn('Manage Collaborators', html)

    def test_empty_group_section_shows_add_access_group_button(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('Access Group', html)

    def test_populated_group_section_shows_card_with_remove_button(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group T Reviewers')
        bind_group_to_catalog_group(group, self.catalog_group)
        GroupMembership.objects.create(user=self.admin_user, group=group, role=curator_role)
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('Group T Reviewers', html)
        self.assertIn('Remove group', html)

    def test_non_admin_curator_sees_no_mutating_controls(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group T Reviewers 2')
        bind_group_to_catalog_group(group, self.catalog_group)
        member = User.objects.create_user(username='tmember', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=curator_role)
        self.client.force_login(member)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('Group T Reviewers 2', html)
        self.assertNotIn('Remove group', html)
        self.assertNotIn('Access Group', html)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role.CatalogCurationSectionTemplateTest --settings pipes.settings.local`
Expected: FAIL — current template still has `sectionAccessModal`/"Manage Collaborators"
and no "Access Group"/"Remove group" strings.

- [ ] **Step 3: Write `pipes/access/templates/partials/curation-section-access.html`**

```django
{# Inline (no-modal) access area for one Curation-page section. Takes the same
   flat variables as partials/collaborators.html: group_bindings, collab_add_url,
   collab_create_url, user_groups, roles, is_admin, catalog_wide_curators, error. #}
<div class="collaborators-panel access-area">

  {% if error %}
  <div class="alert alert-danger py-2 px-3 small mb-3">{{ error }}</div>
  {% endif %}

  <p class="small fw-semibold text-uppercase text-muted mb-2">Access Group</p>

  {% if group_bindings %}
    {% for binding in group_bindings %}
    <div class="border rounded p-3 mb-2">
      <div class="d-flex justify-content-between align-items-center mb-2">
        <h6 class="fw-semibold mb-0">{{ binding.group.name }}</h6>
        {% if is_admin %}
        <form hx-post="{{ binding.revoke_url }}"
              hx-target="closest .collaborators-panel"
              hx-swap="outerHTML">
          {% csrf_token %}
          <input type="hidden" name="_render" value="inline">
          <button type="submit" class="btn btn-link btn-sm text-danger p-0">
            <i class="fa-solid fa-link-slash me-1"></i>Remove group
          </button>
        </form>
        {% endif %}
      </div>
      {% include "partials/group-membership-panel.html" with group=binding.group members=binding.members roles=roles member_add_url=binding.member_add_url is_admin=is_admin extra_hidden_fields="_render:inline" %}
    </div>
    {% endfor %}
  {% else %}
    <div class="d-flex justify-content-between align-items-center border border-dashed rounded p-3 mb-2">
      <span class="text-muted small">No access group attached{% if is_admin %} — no one can curate this section yet{% endif %}.</span>
    </div>
  {% endif %}

  {% if catalog_wide_curators %}
  <p class="small fw-semibold text-uppercase text-muted mb-2 mt-3">Catalog-wide Curators</p>
  <ul class="list-unstyled mb-2">
    {% for membership in catalog_wide_curators %}
    <li class="small text-muted">{{ membership.user.get_full_name|default:membership.user.email }}
      <span class="badge rounded-pill text-bg-secondary" style="font-size:0.6rem;">Catalog-wide</span>
    </li>
    {% endfor %}
  </ul>
  {% endif %}

  {% if is_admin %}
  <p class="small fw-semibold text-uppercase text-muted mb-2 mt-3">
    {% if group_bindings %}Attach Another Group{% else %}Access Group{% endif %}
  </p>
  <div class="row g-2">
    <div class="col-md-6">
      <form hx-post="{{ collab_create_url }}" hx-target="closest .collaborators-panel" hx-swap="outerHTML">
        {% csrf_token %}
        <input type="hidden" name="_render" value="inline">
        <input type="text" name="name" class="form-control form-control-sm mb-2" placeholder="New group name" required>
        <button type="submit" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;">
          <i class="fa-solid fa-plus me-1"></i>Create &amp; Attach
        </button>
      </form>
    </div>
    <div class="col-md-6">
      <form hx-post="{{ collab_add_url }}" hx-target="closest .collaborators-panel" hx-swap="outerHTML">
        {% csrf_token %}
        <input type="hidden" name="_render" value="inline">
        <select name="group_id" class="form-select form-select-sm mb-2" required>
          <option value="" disabled selected>— Select group —</option>
          {% for group in user_groups %}
          <option value="{{ group.pk }}">{{ group.name }}</option>
          {% endfor %}
        </select>
        <button type="submit" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;">
          Attach Existing
        </button>
      </form>
    </div>
  </div>
  {% endif %}

</div>
```

No Bootstrap `.modal` and no JS disclosure toggle at all — the "+ Access Group"/"+
Attach another group" forms are always directly visible (admin-gated by `{% if is_admin
%}`), immediately below the card(s) or the empty-state callout.

`group-membership-panel.html`'s own add/remove/role-update forms (the per-member
controls) also need the `_render=inline` marker on their POSTs when reached from this
partial, since those forms post to `CatalogGroupCollaboratorMemberView`
(add/remove/role-update), one of the four shared views. Check the exact current markup of
`pipes/access/templates/partials/group-membership-panel.html` before deciding the
simplest way to inject it — e.g. add a `<input type="hidden" name="_render" value="{{
render_mode|default:'' }}">` guarded by a new optional `render_mode` param on each of its
three forms (remove button's form, role-update's form, add-member's form), and pass
`render_mode="inline"` only from this new partial's `{% include %}` (the `catalog-detail.html`
modal's own call to this partial passes no `render_mode`, defaulting to the unchanged
behavior). This is simpler and more consistent with the rest of the codebase's explicit
`with`-kwargs style than the `extra_hidden_fields` string shown in the sketch above —
prefer the `render_mode` param in the real implementation; the sketch is illustrative of
intent (every mutating form in this call path must eventually carry `_render=inline`),
not literal.

- [ ] **Step 4: Thread `template_name` through `render_collaborators_partial` and `render_catalog_group_collaborators`**

In `pipes/access/utils.py`, add `template_name='partials/collaborators.html'` as a new
keyword parameter on `render_collaborators_partial`, and use it in place of the hardcoded
string in its `render(request, 'partials/collaborators.html', ctx)` call.

In `pipes/catalog/utils.py`, add `template_name=None` to `render_catalog_group_collaborators`'s
signature, passing it through to `render_collaborators_partial(..., template_name=template_name
or 'partials/collaborators.html')` (or simply omit the kwarg when `None`, relying on
`render_collaborators_partial`'s own default — pick whichever reads cleaner, both are
equivalent).

- [ ] **Step 5: Wire `_render=inline` detection into the four `CatalogGroup*` POST views**

In each of `CatalogGroupAccessGroupAddView.py`, `CatalogGroupAccessGroupRevokeView.py`,
`CatalogGroupCollaboratorCreateView.py`, `CatalogGroupCollaboratorMemberView.py`, before
every call to `render_catalog_group_collaborators(request, catalog_group, ...)`, compute
`template_name = 'partials/curation-section-access.html' if request.POST.get('_render')
== 'inline' else None` once per request-handling method, and pass it through as
`render_catalog_group_collaborators(request, catalog_group, error=error,
template_name=template_name)` (adjust whichever existing call signature each method
already uses — some pass `error=`, some don't). `GET` paths are unaffected (these are all
POST-only views).

- [ ] **Step 6: Update `render_catalog_ungrouped_collaborators` (Task 3) to always use the inline template**

In `pipes/catalog/utils.py`, add `template_name='partials/curation-section-access.html'`
to its existing `render_collaborators_partial(...)` call from Task 3 — unconditional,
since this helper has no legacy (modal) caller.

- [ ] **Step 7: Update `catalog-curation.html`**

Remove the `data-bs-toggle="modal" data-bs-target="#sectionAccessModal-..."` button in
the section header, and the entire `{% for section in sections %}{% if section.access %}
<div class="modal" id="sectionAccessModal-...">...{% endif %}{% endfor %}` block plus its
`hidden.bs.modal`/`htmx:afterRequest` JS listener for `[id^="sectionAccessModal-"]` (keep
that listener for `#catalogAccessModal` only, since the catalog-wide modal is unchanged
per Task constraints).

Inside each section's `<div class="card-body p-0">` (after the items `<table>`, still
inside the card), add, matching the existing file's own `with`-kwargs convention
(flat variable names, not a nested `access` object):

```django
        {% if section.access %}
        <div class="border-top p-3">
          {% include "partials/curation-section-access.html" with group_bindings=section.access.group_bindings user_groups=section.access.user_groups is_admin=section.access.is_admin collab_add_url=section.access.collab_add_url collab_create_url=section.access.collab_create_url roles=section.access.roles catalog_wide_curators=section.access.catalog_wide_curators only %}
        </div>
        {% endif %}
```

(This `with` clause itself still reads `section.access.*` on the *calling* side — that's
just how Django template variable lookup names the source value; the included partial
receives each as its own flat top-level variable, e.g. `group_bindings`, matching exactly
what direct `render()` from `render_collaborators_partial` already provides. This is the
same pattern the current file already uses for its old `{% include
"partials/collaborators.html" with group_bindings=section.access.group_bindings ... %}` —
only the included template name changes.)

- [ ] **Step 8: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curator_role --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 9: Run the full catalog + access test suites**

Run: `docker compose exec app python manage.py test pipes.catalog pipes.access --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 10: Manual check in the browser**

Visit `http://127.0.0.1:8000/catalogs/<pk>/curation/` as a Catalog Admin for a catalog
with at least one `CatalogGroup` and the Ungrouped section. Confirm: no modal opens
anywhere on the page except the catalog-wide "Manage" button (right column); an empty
section shows "+ Access Group"; attaching/creating a group updates the section inline
without a page reload; "Remove group" works and re-renders inline; adding/removing a
member and changing a role all work inline. Then separately visit `catalog-detail.html`
for the same catalog's `CatalogGroup` and confirm its "Group Collaborators" modal still
works exactly as before (proves the `_render` marker didn't break the unmodified call
path). Then log in as a non-admin scoped curator on the Curation page and confirm the
section's group/roster is visible but has no buttons.

- [ ] **Step 11: Commit**

```bash
git add pipes/access/templates/partials/curation-section-access.html pipes/access/templates/partials/group-membership-panel.html pipes/access/utils.py pipes/catalog/templates/catalog-curation.html pipes/catalog/utils.py pipes/catalog/views/CatalogGroupAccessGroupAddView.py pipes/catalog/views/CatalogGroupAccessGroupRevokeView.py pipes/catalog/views/CatalogGroupCollaboratorCreateView.py pipes/catalog/views/CatalogGroupCollaboratorMemberView.py pipes/catalog/tests/test_catalog_curator_role.py
git commit -m "feat: replace per-section Manage Collaborators modal with inline access area"
```

---

### Task 7: Documentation — ADR 0022, ADR table, project-modules, CLAUDE.md

**Files:**
- Create: `docs/ADRs/0022-catalog-curation-page-inline-access.md`
- Modify: `docs/claude/04-adrs-table.md`
- Modify: `docs/claude/02-project-structures.md`
- Modify: `CLAUDE.md`

**Interfaces:**
- Consumes: the finished implementation from Tasks 1–6 (write the ADR to describe what
  was actually built, in the ADRs' present-tense, no-change-history style per
  `CLAUDE.md` §5).

- [ ] **Step 1: Write `docs/ADRs/0022-catalog-curation-page-inline-access.md`**

Cover: the inline per-section access area replacing the "Manage Collaborators" modal on
the Curation page; the one-explicit-group-per-section default with an explicit "+ Attach
another group" escape hatch (still full multi-group capable, matching the underlying
data model); the reintroduced `CatalogUngroupedScope` model and its relationship to ADR
0021 §1/§2 — explicitly framed as a *partial* reversal (the scope comes back, but via an
explicit per-section binding UI, never via name-matched dedicated groups, so ADR 0021's
other decisions — Curator as a plain role, no auto-naming, resource-admin gating with
`user_is_admin_on_every_binding`, last-admin protection — all still apply unchanged to
this new scope); the four new views/URLs and their exact names; the widened
`is_admin or can_curate` gate in `CatalogCurationView` for showing a section's access
area read-only to a non-admin scoped curator. Follow the existing ADR doc shape/header
convention (Date/Updated/Status) used by 0020/0021.

- [ ] **Step 2: Update `docs/claude/04-adrs-table.md`**

Add a new row for `0022 | docs/ADRs/0022-catalog-curation-page-inline-access.md | ...`
one-line summary, and append a short addendum to ADR 0021's row noting the ungrouped
scope is partially reinstated by ADR 0022 (don't rewrite 0021's own row's historical
description — append, per the design doc's instruction to keep 0021 accurate to its own
time).

- [ ] **Step 3: Update `docs/claude/02-project-structures.md`**

In the `catalog` app's long descriptive paragraph, extend the `CatalogCurationView`/
`catalog-curation.html` description to mention: the inline per-section access area
(`partials/curation-section-access.html`) replacing the modal; the new
`CatalogUngroupedScope` model and its four access views; `user_can_curate_ungrouped`; the
widened section-visibility gate for `access`.

- [ ] **Step 4: Update `CLAUDE.md`**

In the project structure tree under `catalog/`, if the existing level of detail lists
model/view filenames for this app (check the current tree before editing — match its
existing granularity, don't add detail nowhere else present), add a brief mention of
`CatalogUngroupedScope` and the new view files, following the file's own established
abbreviation conventions.

- [ ] **Step 5: Commit**

```bash
git add docs/ADRs/0022-catalog-curation-page-inline-access.md docs/claude/04-adrs-table.md docs/claude/02-project-structures.md CLAUDE.md
git commit -m "docs: add ADR 0022 for inline curation-page access redesign"
```

---

### Task 8: Full regression pass

**Files:** none (verification only)

- [ ] **Step 1: Run the full test suite**

Run: `docker compose exec app python manage.py test --settings pipes.settings.local`
Expected: PASS, zero failures/errors.

- [ ] **Step 2: Re-run the manual browser check from Task 6 Step 7 once more end-to-end**

Confirm nothing regressed after the documentation commit (no code changed in Task 7, but
re-verify final state matches expectations).

- [ ] **Step 3: Review the branch diff for stray debug code or leftover TODOs**

Run: `git diff develop...HEAD --stat` and skim the full diff for anything unintentional
(print statements, commented-out code, leftover `id="attach-more-..."` placeholder
oddities from Task 6's template).
