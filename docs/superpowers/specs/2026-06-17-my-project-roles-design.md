# My Project Roles Design

**Date:** 2026-06-17
**Status:** Approved

---

## Overview

Replace the `AccessRoleListView` placeholder with a "My Project Roles" table showing all
projects the requesting user has access to — either via a direct `UserResourceBinding` or
via a `GroupResourceBinding` through a group they belong to. Multiple group bindings on one
project are shown as separate rows with the project cell merged using `rowspan`.

---

## Data Query

`ContentType` for `Entity` is resolved once via `ContentType.objects.get_for_model(Entity)`.

**Direct bindings:**
```python
UserResourceBinding.objects.filter(
    user=user,
    content_type=project_ct,
).select_related('role', 'target')
```
Each yields one row: `group=None`, `group_label="Direct"`, `role`, `role.description`.

**Group bindings:**
```python
GroupResourceBinding.objects.filter(
    group__memberships__user=user,
    content_type=project_ct,
).select_related('group', 'target').distinct()
```
Bulk-fetch user's role per group upfront (no N+1):
```python
membership_role = {
    m.group_id: m.role
    for m in GroupMembership.objects.filter(
        user=user,
        group_id__in=[b.group_id for b in group_bindings]
    ).select_related('role')
}
```
Then `membership_role[binding.group_id]` for each binding.
Yields: `group`, `role`, `role.description`.

Both sets are combined into a flat list of dicts:
```python
{
    'project': Entity,      # the project entity
    'group': AccessGroup,   # None for direct binding
    'group_label': str,     # group.name or "Direct"
    'role': AccessRole,
    'role_description': str,
}
```

Sorted by `(project.name, group_label)`, then grouped by `project.pk` to produce:
```python
[
    {
        'project': Entity,
        'rowspan': int,          # number of rows for this project
        'rows': [
            {'group_label': str, 'role': AccessRole, 'role_description': str},
            ...
        ],
    },
    ...
]
```

Context key: `project_groups` (list of project-group dicts above).

---

## Template

**Page title:** "My Project Roles"
**Breadcrumb:** unchanged (Settings / My Roles or MyProject / My Roles depending on section)

**Table columns:** Project | Access Group | Role | Description

**Project cell:** `<td rowspan="{{ pg.rowspan }}">` on the first row only; omitted on
subsequent rows for the same project. Links to `project_overview`.

**Access Group cell:** group name, or a light-gray badge "Direct" for `UserResourceBinding` rows.

**Role cell:** role name as a colored badge:

| Role | Color |
|------|-------|
| Admin | `#0079C2` |
| Editor | `#7DA544` |
| Contributor | `#00A3E4` |
| Viewer | `#626D72` |

**Description cell:** `role.description` or "—".

**Empty state:** "You have no project roles yet."

---

## Files Changed

| Action | File |
|--------|------|
| Modify | `pipes/access/views/AccessRoleListView.py` |
| Modify | `pipes/access/templates/access-role-list.html` |
