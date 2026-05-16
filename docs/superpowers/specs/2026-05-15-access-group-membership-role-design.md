# Access Group Membership Role Design

**Date:** 2026-05-15
**Status:** Approved

---

## Goal

Replace the role-per-resource-binding model for groups with a role-per-membership model: each user has a role within a group, and that role applies to every resource the group is bound to.

---

## Context

The current model assigns role at the `GroupResourceBinding` level — meaning the whole group shares one role on a given resource. This makes it impossible to have different members of the same group with different permissions. ADR 0003 is updated by this design.

---

## Architecture

### Role resolution after change

```
User's effective role on Resource R
  = max(
      UserResourceBinding.role  (if direct binding exists),
      GroupMembership.role      (for each group bound to R that the user is a member of)
    )
```

The `GroupResourceBinding` becomes a pure group → resource link with no role of its own.

---

## Data Model Changes

### New: `GroupMembership` through model

Replaces the plain `AccessGroup.users` M2M. Adds `role` per membership.

```
GroupMembership
  user        FK → User (CASCADE)
  group       FK → AccessGroup (CASCADE)
  role        FK → AccessRole (CASCADE)
  created_at  DateTimeField (auto_now_add)
  unique_together: (user, group)
  db_table: pipes_group_memberships
```

### Modified: `AccessGroup`

```python
users = ManyToManyField(User, through='GroupMembership', related_name='access_groups', blank=True)
```

No other field changes.

### Modified: `GroupResourceBinding`

`role` field removed. The model becomes:

```
GroupResourceBinding
  group        FK → AccessGroup (CASCADE)
  content_type FK → ContentType (CASCADE)
  object_id    PositiveIntegerField
  created_at   DateTimeField (auto_now_add)
  updated_at   DateTimeField (auto_now)
  unique_together: (content_type, object_id, group)
  db_table: pipes_group_resource_bindings   ← unchanged
```

### Scoped: `UserResourceBinding`

Retained but restricted to creator auto-binding only. Written exclusively by application code
(resource creation signals). Never exposed in the UI for general collaborator management.
All shared access goes through `GroupMembership` + `GroupResourceBinding`.

### Unchanged

- `AccessRole` — no changes

---

## Migration

A single Django migration handles all steps in order:

1. Create `GroupMembership` table
2. Data-migrate: for every row in the existing `AccessGroup.users` M2M table (`pipes_access_groups_users`), create a `GroupMembership` row with `role` = the Viewer role (looked up by `name='Viewer'`). Requires `seedroles` to have run first — guard with a check that the Viewer role exists.
3. Swap `AccessGroup.users` to `through='GroupMembership'`
4. Drop the old auto-created M2M table `pipes_access_groups_users` explicitly via `migrations.DeleteModel` or raw SQL (`RunSQL`)
5. Remove `role` field from `GroupResourceBinding`

Existing members get Viewer as their starting role. Admins can update roles via the UI after migration.

---

## Code Changes

### `pipes/access/models.py`

- Add `GroupMembership` model
- Update `AccessGroup.users` to use `through='GroupMembership'`
- Remove `role` FK from `GroupResourceBinding`

### `pipes/access/utils.py` — `get_user_role_on_object`

Replace the `group_roles` query:

```python
# Before
group_roles = GroupResourceBinding.objects.filter(
    content_type=ct,
    object_id=obj.pk,
    group__users=user,
).select_related('role').values_list('role__level', 'role__name', 'role__id')

# After
from pipes.access.models import GroupMembership
group_roles = GroupMembership.objects.filter(
    user=user,
    group__resource_bindings__content_type=ct,
    group__resource_bindings__object_id=obj.pk,
).select_related('role').values_list('role__level', 'role__name', 'role__pk')
```

### `pipes/access/views/AccessGroupDetailView.py`

- `_base_ctx`: pass `members` as `GroupMembership` queryset (with `select_related('user', 'role')`) instead of `group.users.all()`
- `post_add_member`: accept `role_id` from POST, create `GroupMembership(user, group, role)` instead of `group.users.add(user)`
- `post_remove_member`: delete `GroupMembership` row instead of `group.users.remove(user)`

### `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`

Remove `role_id` from POST handling and from `GroupResourceBinding.objects.get_or_create()` — no role on the binding anymore.

### `pipes/configloader/templates/partials/config-record-collaborators.html`

Remove the role selector from the "Add Group" form. Show member count instead of role badge on each group binding row.

---

## UI Changes

### Group detail page (`access-group-detail.html`, `access-group-members-partial.html`)

**Member table** — add Role column showing each member's role. Role is editable: clicking it opens an inline dropdown (HTMX POST to new `access_group_member_role_update` endpoint).

**Add Member form** — add a Role selector (dropdown of all `AccessRole` options, default Viewer). POST includes `user_id` + `role_id`.

### Collaborator panel (ConfigRecord)

**Add Group form** — remove the role dropdown. Just pick a group; the group's per-member roles apply automatically.

**Group bindings list** — replace role badge with member count badge (e.g. "3 members").

**Direct user add form** — removed. `UserResourceBinding` is no longer exposed in the UI. All
collaborator access is managed through groups.

---

## New URL / View

`POST /access/groups/<pk>/members/<uid>/role/` — update a member's role.

View: `AccessGroupMemberRoleUpdateView` in `pipes/access/views/`.

Accepts `role_id` from POST. Returns updated `access-group-members-partial.html` via HTMX.

---

## Role Resolution Invariant

At least one user must retain Admin access on every resource. The last-admin check in `ConfigRecordAccessGroupRevokeView._last_admin_check` must be updated to query via `GroupMembership` rather than `GroupResourceBinding.role`.

Specifically: a group binding contributes Admin access to a resource only if at least one `GroupMembership` for that group has `role__level >= 4`.

---

## Testing

- `GroupMembership` created with correct role on member add
- `get_user_role_on_object` returns correct highest role across group memberships + direct binding
- Role update endpoint changes membership role
- Last-admin check blocks removal of last Admin-level member via group
- Data migration: existing M2M members land in `GroupMembership` with Viewer role
- `GroupResourceBinding` no longer has `role` field after migration
