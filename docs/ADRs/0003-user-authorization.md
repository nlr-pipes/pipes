# ADR 0003 — Authorization (Identity & Access Control)

**Date:** 2026-05-08
**Status:** Accepted

---

## Context

PIPES needs fine-grained access control over resources (Projects, Catalog entries) with
support for both group-based and individual user permissions. The previous design conflated
group membership with role — a user's role was attached to their group membership, meaning
a user had the same role in every resource the group was bound to.

---

## Decision

### Separation of concerns

Two distinct concerns are handled independently:

- **Identity** — who a user is and what organization they belong to (`UserProfile`, `Organization`)
- **Access Control** — which resources a user can access at what permission level (`AccessGroup`, `GroupResourceBinding`, `UserResourceBinding`, `AccessRole`)

### Identity models

**`UserProfile`** — `OneToOne` extension of Django's `auth.User`. Stores profile/identity data.

**`Organization`** — employer or institutional affiliation. Pure metadata, no access control
logic. A user belongs to one Organization.

### Access control: role at the binding level

Role is assigned at the **resource binding**, not at the group membership level. This matches
the pattern used by GitHub and Jira.

- A user belongs to many groups with no inherent role
- Role is determined when a group (or user) is bound to a resource
- Multiple groups can be bound to the same resource, each with their own role
- Individual users can be bound directly for fine-grained access or role override
- If a user has both group and direct bindings on the same resource, **highest role wins**

### AccessRole

Predefined roles seeded via `seedroles` management command. Level is an integer — higher means
more privileges.

| Role        | Level | Description                                      |
|-------------|-------|--------------------------------------------------|
| Viewer      | 1     | Read-only access                                 |
| Contributor | 2     | Limited write (e.g. dataset check-in, no delete) |
| Editor      | 3     | Full write including delete                      |
| Admin       | 4     | Full write + user management + resource settings |

`Owner` role is intentionally excluded. Domain ownership (e.g. the PI of a project) is stored
as metadata on the resource, not as a PIPES access role.

### AccessGroup

A standalone, reusable named group of Users. Not auto-created per resource.

```
AccessGroup
  name        CharField
  description CharField (nullable)
  created_by  FK → User
  users       ManyToMany → User   (no role — role is on the binding)
```

### GroupResourceBinding

Binds an `AccessGroup` to a resource with a role. Uses Django's `ContentType` framework so the
same pattern works for any resource type without code changes.

```
GroupResourceBinding
  group        FK → AccessGroup
  content_type FK → ContentType
  object_id    PositiveIntegerField
  target       GenericForeignKey
  role         FK → AccessRole
  unique_together: (content_type, object_id, group)
```

### UserResourceBinding

Binds an individual `User` directly to a resource with a role.

```
UserResourceBinding
  user         FK → User
  content_type FK → ContentType
  object_id    PositiveIntegerField
  target       GenericForeignKey
  role         FK → AccessRole
  unique_together: (user, content_type, object_id)
```

### Effective role resolution

1. Collect role from `UserResourceBinding` if it exists
2. Collect roles from all `GroupResourceBinding` records where the user is a group member
3. Effective role = highest level among all collected roles

**Admin constraint:** At least one user must have Admin access on a resource at all times.
Before removing or downgrading the last Admin binding, the system blocks the operation.

### Resource creation

On `Project` (and Catalog entries) creation, a `UserResourceBinding` is auto-created giving
`created_by` the `Admin` role.

### Key queries

```python
# "What resources do I have access to?" (Workspace view)
UserResourceBinding.filter(user=request.user)            # direct
AccessGroup.filter(users=request.user)                   # → GroupResourceBinding → resources

# "Does this user have at least Contributor access?"
UserResourceBinding.filter(user=u, content_type=ct, object_id=oid, role__level__gte=2).exists()
# OR
GroupResourceBinding.filter(content_type=ct, object_id=oid, role__level__gte=2, group__users=u).exists()
```

---

## Alternatives Considered

- **Role on group membership** (previous design) — rejected because a user's role would be
  the same on every resource the group was bound to, making fine-grained per-resource control
  impossible without creating a separate group per resource.
- **django-guardian** (object-level permissions) — rejected; adds a dependency for a pattern
  we can implement directly with two binding models and ContentType.

---

## Consequences

- `pipes/access` app holds `AccessRole`, `AccessGroup`, `GroupResourceBinding`, `UserResourceBinding`.
- `Person` and `Team` Django apps removed — data stored in `Project.metadata` JSON.
- `GroupMembership` model replaced by plain M2M on `AccessGroup.users`.
- Auto-created AccessGroup per resource removed — groups are now standalone and reusable.
