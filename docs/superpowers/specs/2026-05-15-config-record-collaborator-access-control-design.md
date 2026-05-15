# ConfigRecord Collaborator Access Control

**Date:** 2026-05-15
**Status:** Approved

---

## Overview

Allow authenticated PIPES users to collaborate on `ConfigRecord`s by granting other registered users — or named groups of users — scoped access (Viewer, Contributor, Editor, or Admin) before and after submission. Access is managed via the existing RBAC models in `pipes/access` (`AccessGroup`, `GroupResourceBinding`, `UserResourceBinding`) with no new models required.

---

## Scope

This spec covers:

1. `AccessGroup` management UI — create, view, edit membership, delete groups
2. Per-`ConfigRecord` access panel — bind groups and individual users with roles; revoke bindings

It does **not** cover:
- Applying the same collaborator UI to other resource types (Project, DiagramRecord, etc.) — those are future work
- Invitation flow for non-registered users — only existing Django users are supported
- Role changes on existing bindings — revoke and re-grant with new role instead

---

## Data Layer

No new models or migrations are required beyond what ADR 0004 already plans.

The existing models cover all cases:

- `AccessGroup` + `AccessGroup.users` (M2M) — group and membership
- `GroupResourceBinding(group, content_type, object_id, role)` — bind a group to a `ConfigRecord` with a role
- `UserResourceBinding(user, content_type, object_id, role)` — bind an individual user to a `ConfigRecord` with a role

`ConfigRecord` is used as the `content_type` target on both binding models (`object_id = config_record.pk`). On record creation, `created_by` is auto-bound with `Admin` role via `UserResourceBinding` (already specified in ADR 0004).

---

## Section 1 — AccessGroup Management

### Who can use it
Any authenticated user. A user can only manage groups they created (`created_by = request.user`). They cannot edit or delete groups they are a member of but did not create.

### URLs

| Method | URL | Action |
|--------|-----|--------|
| GET | `/access/groups/` | List groups the current user created |
| GET | `/access/groups/create/` | Create group form |
| POST | `/access/groups/create/` | Save new group |
| GET | `/access/groups/<id>/` | Group detail — members, rename |
| POST | `/access/groups/<id>/members/add/` | Add a user to the group (HTMX) |
| POST | `/access/groups/<id>/members/<uid>/remove/` | Remove a user from the group (HTMX) |
| POST | `/access/groups/<id>/delete/` | Delete the group |

### Views (`pipes/access/views/`)

**`AccessGroupListView`**
- `LoginRequiredMixin` + `ListView`
- Queryset: `AccessGroup.objects.filter(created_by=request.user)`
- Template: `access-group-list.html`

**`AccessGroupCreateView`**
- `LoginRequiredMixin` + `CreateView`
- Form fields: `name` (required), `description` (optional)
- On save: sets `created_by = request.user`; redirects to group detail
- Template: `access-group-create.html`

**`AccessGroupDetailView`**
- `LoginRequiredMixin` + `DetailView`
- Guards: only `created_by` may view and manage; others get `403`
- Context: group members list; user search input for adding members
- Add member: HTMX `POST` to `members/add/` — accepts a username or user ID; returns refreshed member list partial
- Remove member: HTMX `POST` to `members/<uid>/remove/` — returns refreshed member list partial
- Template: `access-group-detail.html`

**`AccessGroupDeleteView`**
- `LoginRequiredMixin` + POST-only `View`
- Guards: only `created_by` may delete
- Blocks deletion if any `GroupResourceBinding` exists for this group — returns error: "This group is bound to N record(s). Remove all bindings first."
- On success: deletes group, redirects to list
- Template (confirmation): `access-group-confirm-delete.html`

### User search for member add
A `GET /access/users/search/?q=<query>` endpoint returns a JSON list of `{id, username, email}` for users matching the query (username or email prefix, case-insensitive). Used by the add-member autocomplete input. Requires `LoginRequired`. Returns at most 20 results.

---

## Section 2 — Per-Record Access Panel

### Location
A collapsible "Collaborators" panel in the **right sidebar** of the `ConfigRecord` edit/detail page. Uses the existing three-column layout from `base.html`.

### Visibility and permissions
- **Any user with at least Viewer access** on the record can see the current bindings list (read-only).
- **Add and Revoke actions** are only rendered for users with `Admin` role on the record.

### Panel structure

```
Collaborators
─────────────────────────────
Groups
  [NREL Modeling Team]  [Editor]   [Revoke]
  [External Partners]   [Viewer]   [Revoke]

Users
  [jsmith]   [Admin]   (creator — cannot revoke)
  [alee]     [Viewer]  [Revoke]

─────────────────────────────
Add a Group (Admin only)
  [Group dropdown ▼]  [Role dropdown ▼]  [Grant]

Add a User (Admin only)
  [Search user...]   [Role dropdown ▼]   [Grant]

→ Manage your groups
```

### New URLs on `configloader`

| Method | URL | Action |
|--------|-----|--------|
| POST | `/workspace/configs/<id>/access/group/add/` | Bind a group to this record |
| POST | `/workspace/configs/<id>/access/group/<gid>/revoke/` | Revoke a group binding |
| POST | `/workspace/configs/<id>/access/user/add/` | Bind a user to this record |
| POST | `/workspace/configs/<id>/access/user/<uid>/revoke/` | Revoke a user binding |

All four are HTMX endpoints. Each returns a refreshed partial of the full bindings list (groups + users sections). Non-Admin requests return `403`.

### Views (`pipes/configloader/views/`)

**`ConfigRecordAccessGroupAddView`**
- Requires: `Admin` role on the `ConfigRecord`
- Input: `group_id`, `role_id` (POST body)
- Action: creates `GroupResourceBinding(group, content_type=ConfigRecord CT, object_id=record.pk, role)`
- Blocks: duplicate binding (same group already bound — return inline error)
- Returns: refreshed bindings partial

**`ConfigRecordAccessGroupRevokeView`**
- Requires: `Admin` role on the `ConfigRecord`
- Action: deletes matching `GroupResourceBinding`
- Blocks: if revoking this binding would leave no `Admin` binding on the record (ADR 0003 constraint) — return inline error
- Returns: refreshed bindings partial

**`ConfigRecordAccessUserAddView`**
- Requires: `Admin` role on the `ConfigRecord`
- Input: `user_id` (resolved from username/email search), `role_id`
- Action: creates `UserResourceBinding(user, content_type=ConfigRecord CT, object_id=record.pk, role)`
- Blocks: duplicate binding; also blocks adding the `created_by` user (already bound at Admin)
- Returns: refreshed bindings partial

**`ConfigRecordAccessUserRevokeView`**
- Requires: `Admin` role on the `ConfigRecord`
- Action: deletes matching `UserResourceBinding`
- Blocks: if target user is `created_by` (creator binding is permanent); if revoking leaves no `Admin`
- Returns: refreshed bindings partial

### Role dropdown
Populated from `AccessRole.objects.all().order_by('level')` — all four roles (Viewer, Contributor, Editor, Admin) are available to grant.

### Group dropdown
Populated from `AccessGroup.objects.filter(created_by=request.user)` — a user can only grant groups they own.

### User search
Reuses the same `GET /access/users/search/?q=` endpoint described in Section 1.

---

## Last-Admin Guard

Before any revoke operation (group or user), the system checks:

```python
urb_admin = UserResourceBinding.objects.filter(
    content_type=ct, object_id=record.pk, role__level__gte=4
).exclude(pk=urb_being_removed.pk if isinstance(binding, UserResourceBinding) else None)

grb_admin = GroupResourceBinding.objects.filter(
    content_type=ct, object_id=record.pk, role__level__gte=4
).exclude(pk=grb_being_removed.pk if isinstance(binding, GroupResourceBinding) else None)

if not urb_admin.exists() and not grb_admin.exists():
    # block and return inline error
```

This ensures at least one Admin binding remains on every `ConfigRecord` at all times.

---

## Navigation Integration

- The "Manage your groups →" link in the Collaborators panel points to `/access/groups/`.
- The `/access/groups/` list page links back to the records each group is bound to (via `GroupResourceBinding` reverse lookup) so users can see where a group is in use before deleting.
- The access section is linked from the top nav or the workspace sidebar under "Access" (alongside the existing `access/roles/` placeholder).

---

## Error Handling

| Condition | Response |
|-----------|----------|
| Non-Admin attempts add/revoke | `403` — "You do not have permission to manage access on this record." |
| Duplicate binding | Inline error — "This group/user already has access." |
| Revoking last Admin | Inline error — "Cannot revoke: at least one Admin must remain." |
| Revoking creator's binding | Inline error — "The record creator's binding cannot be revoked." |
| Deleting group with active bindings | Error — "This group is bound to N record(s). Remove all bindings first." |
| User search returns no match | Inline message — "No matching user found." |

---

## Testing

- Unit tests for the last-Admin guard logic (edge cases: one group Admin + one user Admin; removing one is allowed, removing both in sequence is blocked)
- Unit tests for `AccessGroupDeleteView` block when bindings exist
- Integration tests (`APITestCase`) for all four access HTMX endpoints: happy path, `403` for non-Admin, duplicate binding, last-Admin block
- Integration test for `AccessGroupCreateView` and member add/remove
- No front-end tests — HTMX partial rendering is verified manually
