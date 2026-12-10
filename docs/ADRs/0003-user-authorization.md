# ADR 0003 — Authorization (Identity & Access Control)

**Date:** 2026-05-08
**Updated:** 2026-05-15, 2026-06-11, 2026-06-30, 2026-07-02, 2026-07-07, 2026-10-21, 2026-10-31, 2026-11-01, 2026-11-06, 2026-11-23, 2026-11-30, 2026-12-01, 2026-12-09
**Status:** Accepted

---

## Context

PIPES needs fine-grained access control over resources (Projects, Catalog entries, ConfigRecords,
DiagramRecords) with support for both group-based and individual user permissions.

The original design assigned role at the `GroupResourceBinding` level — meaning all users in a
group shared one role on a given resource. This was revised to support different roles per
group member, so that Alice can be Editor and Bob Viewer within the same group, with those
roles applying consistently across every resource the group is bound to.

---

## Decision

### Separation of concerns

Two distinct concerns are handled independently:

- **Identity** — who a user is and what organization they belong to (`UserProfile`, `Organization`)
- **Access Control** — which resources a user can access at what permission level (`AccessGroup`, `GroupMembership`, `GroupResourceBinding`, `UserResourceBinding`, `AccessRole`)

### Identity models

**`UserProfile`** — `OneToOne` extension of Django's `auth.User`. Stores profile/identity data.

**`Organization`** — employer or institutional affiliation. Pure metadata, no access control
logic. A user belongs to one Organization.

### Access control: role at the membership level

Role is assigned at the **group membership**, not at the resource binding or the group itself.

- A user joins a group with a specific role (`GroupMembership.role`)
- That role applies to every resource the group is bound to via `GroupResourceBinding`
- `GroupResourceBinding` is a pure group → resource link — it carries no role of its own
- Individual users can still be bound directly to a resource via `UserResourceBinding` for
  fine-grained access or role override
- If a user has both group memberships and a direct binding on the same resource, **highest role wins**

This matches the mental model: "I added Alice to my group as an Editor — she can edit
everything I share with that group."

### AccessRole

Predefined roles seeded via `sync_roles` management command. Level is an integer — higher means
more privileges.

| Role        | Level | Description                                      |
|-------------|-------|--------------------------------------------------|
| Viewer      | 1     | Read-only access to resources (projects, catalogs, catalog groups, and their contents). No create, edit, or delete buttons shown in the UI. |
| Contributor | 2     | Can create model, model_run, dataset, and task entities (and catalog_model/catalog_dataset in the catalog). Can create, save, and submit config records (including project and catalog item submissions). Cannot create project_run directly. Cannot delete. |
| Editor      | 3     | Full CRUD on resources (including project_run creation) except managing collaborators/access groups and memberships. |
| Curator     | 4     | Catalog-only. Grants no general CRUD access — see ADR 0020. May change a catalog item's curation status within catalogs they are explicitly assigned to curate, via an exact-match check that Admin does not automatically satisfy. |
| Admin       | 5     | Full CRUD + manage access groups, members, and memberships on resources they administer. |

`Admin` is the highest role on the ordinary ladder. Curator sits between Editor and Admin
numerically but is checked differently for its one purpose (ADR 0020 §1, ADR 0029 §7). Every
other `min_level`/`role.level >=` check in the app treats Admin as the highest attainable role,
so Curator never satisfies an Admin-level check. Curation is a check by role name: Curator or
Admin on the catalog, the item's group, or the ungrouped section. Domain
ownership (e.g. the PI of a project) is stored as metadata on the resource
(`Project.metadata['owner']`), not as a PIPES access role.

### AccessGroup

A standalone, reusable named group of Users. Not auto-created per resource.

```
AccessGroup
  name        CharField
  description CharField (nullable)
  created_at  DateTimeField (auto_now_add)
  updated_at  DateTimeField (auto_now)
  users       ManyToManyField → User (through GroupMembership, through_fields=(group, user))
```

The creator receives an Admin `GroupMembership` on creation. There is no `created_by` field —
any member with Admin role (level 5) can manage the group. Group management includes: adding
members, removing members, changing member roles, and deleting the group. Members with Editor
or lower roles can view the group and its member list but cannot perform any management actions.

### GroupMembership

The through model for `AccessGroup.users`. Assigns a role to each user within a group.

```
GroupMembership
  user        FK → User
  group       FK → AccessGroup
  role        FK → AccessRole
  created_at  DateTimeField (auto_now_add)
  unique_together: (user, group)
  db_table: pipes_group_memberships
```

A user's membership role is the role they hold on every resource the group is bound to.

### GroupResourceBinding

Binds an `AccessGroup` to a resource. Uses Django's `ContentType` framework so the same pattern
works for any resource type. Carries no role — role is on `GroupMembership`.

```
GroupResourceBinding
  group        FK → AccessGroup
  content_type FK → ContentType
  object_id    PositiveIntegerField
  target       GenericForeignKey
  created_at   DateTimeField (auto_now_add)
  updated_at   DateTimeField (auto_now)
  unique_together: (content_type, object_id, group)
  db_table: pipes_group_resource_bindings
```

### UserResourceBinding

Retained for a single purpose: auto-binding the resource creator as Admin on creation.
It is **not exposed in the UI for general collaborator management** — all shared access
goes through `GroupMembership` + `GroupResourceBinding`.

```
UserResourceBinding
  user         FK → User
  content_type FK → ContentType
  object_id    PositiveIntegerField
  target       GenericForeignKey
  role         FK → AccessRole
  created_at   DateTimeField (auto_now_add)
  updated_at   DateTimeField (auto_now)
  unique_together: (user, content_type, object_id)
  db_table: pipes_user_resource_bindings
```

**Scope:** only ever written by application code (resource creation signal). Never written
directly by a user through the UI or API. The creator's Admin binding ensures there is always
at least one Admin on every resource without requiring a group to be created.

**Not displayed in the collaborators list.** `collaborators_context` in `pipes/access/utils.py`
only renders rows from `GroupMembership` on bound groups. `UserResourceBinding` rows are
internal implementation details — showing them alongside group rows causes duplication
(creator appears twice when they are also a member of an attached group). The deletion
access check (`user_has_role_on_object(..., min_level=5)`) still reads `UserResourceBinding`
rows — hiding them from display does not affect access enforcement.

**`is_admin` in `collaborators_context`:** `collaborators_context` returns an `is_admin` key
(`request.user.is_superuser or user_has_role_on_object(request.user, resource, min_level=5)`).
Views that set their own `is_admin` in context and then call `ctx.update(collaborators_context(...))`
must not set `is_admin` before the update — the `collaborators_context` value is authoritative
and includes the superuser check. The superuser check is required here; omitting it causes
superusers without explicit `GroupResourceBinding`s to lose admin UI access.

**`collaborators_context` prefix args:** When the add/revoke URLs require extra path segments
before `<resource_pk>` (e.g. CatalogGroup views which need `<catalog_pk>/<cgid>`), pass
`add_url_prefix_args` and `revoke_url_prefix_args` lists. Each `GroupResourceBinding` object is
annotated with a pre-built `.revoke_url` attribute, so the collaborators partial reads
`{{ binding.revoke_url }}` directly — no template dict lookup needed. When used for a resource
that does not control its own Admin (e.g. `CatalogGroup`, where Admin lives on the parent
`Catalog`), override `is_admin` in context after calling `collaborators_context`.

**`collaborators.html` partial:** Uses `class="collaborators-panel"` (not a fixed `id`) and
`hx-target="closest .collaborators-panel"` on every form it renders, so the partial can safely
be embedded multiple times on one page (e.g. per-group access modals on the catalog detail page)
without ID collisions. Each bound group renders as its own card: group name, an admin-only
"Unbind group" action, and that group's full membership roster via the
`partials/group-membership-panel.html` sub-partial (columns Email | Name | Role | Since | remove).
On `Catalog`/`CatalogGroup` — the only resource types `collaborators_context` is called with
member-management URL names for (ADR 0021) — every row's Role is an inline `<select>` and every
row has a Remove control, both gated on resource-admin rather than the group's own internal-admin
status; a visible "Add member" search-and-role-pick control sits below the roster. On every other
resource type (`Entity`, `ConfigRecord`), no member URL names are passed, so the same roster
renders read-only — role badges only, no remove/add controls.

Below the group list, an admin-only action row offers two explicit, side-by-side actions
(ADR 0021): **"+ New Group"** (a plain text input for the group's own name — never
auto-generated — that creates the group, makes the acting admin its Admin member, and binds it
to the resource in one step; shown only when the view passes a `create_url_name`, currently
`Catalog`/`CatalogGroup` only) and **"Attach Existing Group"** (a `<select>` of groups the acting
admin already belongs to — the same `AccessGroup.objects.filter(memberships__user=request.user)`
query, scoped identically across every resource type this panel serves). On a `CatalogGroup`'s
panel specifically, a read-only "Curators" list above this action row shows which
members hold Curator on the parent `Catalog` (tagged "Catalog-wide") — context key
`catalog_wide_curators` — since a catalog-wide Curator can also curate that group's items but
would not otherwise show up on the group's own panel.

**Collaborators inline card (all resource detail pages):** Identical grouped layout — grouped by `AccessGroup`, Creator row pinned first (Creator badge in `#0079C2`). "Manage" button (Admin only) opens the collaborators modal. On close, an Alpine.js `changed` flag triggers a page reload so the inline card reflects the new state. A `collaboratorGranted` custom event auto-closes the modal after a successful grant. Card header background `#f8f9fa` (light gray), consistent across all pages (config-record-update, catalog-detail, project-overview, catalog-model-detail, catalog-dataset-detail).

### UI button visibility

Templates gate action controls using three context boolean flags passed by each view:

| Flag | Level | Where computed |
|------|-------|----------------|
| `is_contributor` | ≥ 2 | view sets explicitly |
| `is_editor` | ≥ 3 | view sets explicitly |
| `is_admin` | ≥ 4 | `collaborators_context` sets it, or view sets it directly |

All three include `request.user.is_superuser` as the leading OR condition so Django superusers always see all controls.

**Project pages — button gating:**

| Button / control | Min role | Template check |
|------------------|----------|----------------|
| "+ Run" (create project_run) — run list | Editor (3) | `{% if is_editor %}` |
| "+ Models" (create model) — run detail | Contributor (2) | `{% if is_contributor %}` |
| "+ Model Run" — model detail | Contributor (2) | `{% if is_contributor %}` |
| "+ Dataset" — model run detail | Contributor (2) | `{% if is_contributor %}` |
| "+ Tasks" — dataset detail | Contributor (2) | `{% if is_contributor %}` |
| Actions dropdown, "Update Project Run" — run detail (`project_run_update`) | Editor (3) on the owning project | `{% if is_editor %}` |
| Delete — run detail Danger Zone | Admin (5) | `{% if is_admin %}` |
| "New Team" — team list (`project_team_create`) | Editor (3) on the project | `{% if is_editor %}` |
| Actions dropdown, "Edit Team" — team detail (`project_team_update`) | Editor (3) on the project | `{% if is_editor %}` |
| Delete — team detail Danger Zone (`project_team_delete`) | Admin (5) on the project | `{% if is_admin %}` |
| Actions dropdown, "Edit Model" — model detail (`project_model_update`) | Editor (3) on the owning project | `{% if is_editor %}` |
| Delete — model detail Danger Zone (`project_model_delete`) | Admin (5) | `{% if is_admin %}` |
| Actions dropdown, "Edit Model Run" — model run detail (`project_model_run_update`) | Editor (3) on the owning project | `{% if is_editor %}` |
| Delete — model run detail Danger Zone (`project_model_run_delete`) | Admin (5) | `{% if is_admin %}` |
| Actions dropdown, "Edit Dataset" — dataset detail (`project_dataset_update`) | Editor (3) on the owning project | `{% if is_editor %}` |
| Delete — dataset detail Danger Zone (`project_dataset_delete`) | Admin (5) | `{% if is_admin %}` |
| Actions / Delete — project overview | Admin (5) | `{% if is_admin %}` (pre-existing) |
| Actions dropdown, "Edit Task" — task detail (`project_task_update`) | Editor (3) on the owning project | `{% if is_editor %}` |
| Delete — task detail Danger Zone (`project_task_delete`) | Editor (3) on the project | `{% if is_editor %}` |
| Collaborators management | Admin (5) | `{% if is_admin %}` |

Delete confirmation modals are also wrapped in `{% if is_admin %}` (or `{% if is_editor %}` for tasks) so they are excluded from the DOM entirely for non-privileged users.

**Catalog pages:** Actions (delete) on `catalog-model-detail.html` and `catalog-dataset-detail.html` are gated by `{% if is_admin %}` where `is_admin` is computed against the catalog item's effective role via `get_user_role_on_catalog_item`.

### Effective role resolution

```
User's effective role on Resource R
  = max(
      UserResourceBinding.role            (direct binding, if any),
      GroupMembership.role                (for each group bound to R the user is a member of)
    )
```

1. Check `UserResourceBinding` for a direct user → resource binding
2. Find all `GroupResourceBinding` records for R, then collect `GroupMembership.role` for the
   user across those groups
3. Effective role = highest level among all collected roles

**Admin constraint:** At least one user must have Admin access on a resource at all times.
Before removing or downgrading the last Admin binding (direct or via group), the system blocks
the operation. A group binding contributes Admin access only if at least one `GroupMembership`
for that group has `role__level >= 4`.

### Resource creation

On `Project`, `ConfigRecord`, `DiagramRecord`, and Catalog entry creation, a `UserResourceBinding`
is auto-created giving `created_by` the `Admin` role.

### Key queries

```python
# "What resources does this user have access to?"
UserResourceBinding.filter(user=u)           # direct
GroupMembership.filter(user=u).values('group')  # → GroupResourceBinding → resources

# "What is this user's effective role on obj?"
# (see pipes/access/utils.py: get_user_role_on_object)

# "Does this user have at least Editor access on obj?"
user_has_role_on_object(user, obj, min_level=3)

# "Who has Admin on this ConfigRecord?"
UserResourceBinding.filter(content_type=ct, object_id=pk, role__level__gte=4)
# + users with Admin GroupMembership in any group bound to this record:
GroupMembership.filter(
    role__level__gte=4,
    group__resource_bindings__content_type=ct,
    group__resource_bindings__object_id=pk,
)
```

### Access Groups UI

#### Navigation

The **Settings** link in the top navigation bar is the entry point to the access
management section. It links to `access_group_list`.

The `access-left-sidebar.html` sidebar is used by all access pages and provides two nav items:
- **My Groups** (`access_group_list`) — active on list, detail, and create pages
- **My Project Roles** (`access_role_list`)

#### My Groups Listing (`/access/groups/`, `/project-space/groups/`)

The listing shows **all groups the requesting user is a member of**. The table is a flat
rowspan layout: Group (merged across all its member rows) | Member Name+Org | Role | Manage button.
All members of each group are fetched in a single bulk query (`all_members` annotated on each
group object). Even-numbered groups are striped (`#f8f9fa`).

Groups where the user holds Admin (level 5) display a **Manage** button. Non-admin members
see the group in the list but the detail page is read-only.

#### Editing a Group (`AccessGroupUpdateView`)

The group detail page's Actions dropdown (Admin/level-5 members only, same gate as
add/remove member) has an **Edit Group** item above the Danger Zone, linking to
`/access/groups/<pk>/edit/` (section-aware: `/project-space/groups/<pk>/edit/`,
`/catalog-space/groups/<pk>/edit/`). A plain name/description form (same shape as
`access-group-create.html`) — saves and redirects back to the detail page; a blank name
re-renders the form with an error, same validation as group creation.

Context from `AccessGroupListView.get_context_data`: `manageable_group_ids` (set of PKs),
`group.my_role` (role name string), `group.all_members` (list of `GroupMembership` objects).

Role badges are color-coded: Admin=`#0079C2`, Editor=`#7DA544`, Contributor=`#00A3E4`, Viewer=`#626D72`.

#### Deleting a Blocked Group (`AccessGroupDeleteView`)

When a group can't be deleted because one or more `GroupResourceBinding`s still exist,
`access-group-confirm-delete.html` lists every bound resource as a clickable link to that
resource's own page (currently resolvable for `Catalog` and `CatalogGroup`; an unresolvable
resource type renders without a link), alongside the role(s) that group's members hold —
answering "what do I need to unbind first" directly, rather than showing a bare blocking count.

#### Collaborators Panel on `Catalog`/`CatalogGroup` Pages (ADR 0021)

A `Catalog` or `CatalogGroup`'s own Collaborators panel (reached from `catalog-detail.html`'s
"Manage" button or a group section's "Group Collaborators" button, not from the standalone
`/access/groups/` pages above) is a dual-action panel, not a single "Add a Group" `<select>`.
Admins see two explicit, side-by-side actions — **"+ New Group"** (type the group's own name,
create it, and bind it to the resource in one step; the acting admin becomes its Admin member)
and **"Attach Existing Group"** (a `<select>` scoped to groups the acting admin already belongs
to, same as every other resource's collaborator panel) — plus full inline membership editing
(add member, remove member, change role) for every group already bound, gated on being Admin of
the Catalog/CatalogGroup itself rather than Admin inside the group. See the `collaborators.html`
partial description under **GroupResourceBinding** above for the full mechanics, and ADR 0021 for
the design rationale (including the last-admin-safety check that blocks an edit which would leave
any bound resource with zero Admins).

#### My Roles (`/access/roles/`, `/project-space/roles/`, `/catalog-space/roles/`)

`AccessRoleListView` is section-aware via `_section_from_request`. When accessed from the
catalog section (`/catalog-space/roles/`), it renders catalog-specific roles; otherwise it shows
project roles.

**Project roles** (`/project-space/roles/`): shows all projects the requesting user has access to —
via direct `UserResourceBinding` or via `GroupResourceBinding` through a group they belong to.
Table columns: Project (merged `rowspan`) | Access Group (linked or "Direct" badge) | Description | My Role (color-coded badge).
Description shows the access group's own description when the row is group-based; "Direct resource binding" when the row is a direct `UserResourceBinding`.
Context key: `project_groups` — list of `{project, rowspan, rows[{group, group_label, role, role_description}]}`.
Only the active session family's project entities are shown.

**Catalog roles** (`/catalog-space/roles/`): shows one card per `Catalog` the user has any binding on.
Superusers see all catalogs with an implicit Admin role.
Each card has a flat table with five columns: Catalog | Catalog Group | Access Group | Description | My Role.
Description shows the access group's own description when group-based; "Direct resource binding" for direct bindings.
- Catalog-level rows: catalog name (`rowspan`), catalog group "—", bound access group (or "Direct" badge), user's membership role
- CatalogGroup-level rows: catalog name (continued rowspan), group name, bound access group, role
Context key: `catalog_role_groups` — list of `{catalog, rows[{catalog_group, group, role}], total_rows}`.

#### Breadcrumb convention

All access pages use `Settings` as the root breadcrumb (links to `access_group_list`):

| Page | Breadcrumb |
|------|-----------|
| My Groups list | `Settings / My Groups` |
| Group detail | `Settings / My Groups / Group(<name>)` |
| New Group | `Settings / My Groups / New Group` |
| Edit Group | `Settings / My Groups / Group(<name>) / Edit` |
| Delete Group | `Settings / My Groups / Group(<name>) / Delete` |
| My Roles | `Settings / My Roles` |

---

## Alternatives Considered

- **Role on GroupResourceBinding** (original design) — all members of a group share one role
  per resource. Rejected because it's impossible to give different members different access
  without creating a separate group per member.
- **Role on group membership + per-binding cap** — binding can override/cap the membership role
  per resource. Rejected as unnecessarily complex; the simpler model (role travels with the
  person) meets current requirements.
- **Remove UserResourceBinding entirely** — replace with a personal group per user. Rejected
  because it adds 3 records (group + membership + binding) and a semantically meaningless
  group for every resource creation. Keeping `UserResourceBinding` for the creator auto-binding
  is simpler and cleaner.
- **Use UserResourceBinding for general collaborator management** — rejected because it creates
  two parallel collaborator management flows in the UI. All shared access goes through groups
  for a consistent model; `UserResourceBinding` is application-internal only.
- **django-guardian** (object-level permissions) — rejected; adds a dependency for a pattern
  we can implement directly with two binding models and ContentType.

---

## Consequences

- `GroupMembership` replaces the plain `AccessGroup.users` M2M. A migration data-migrates
  existing members to `GroupMembership` with `role=Viewer`.
- `GroupResourceBinding.role` field is removed. Role now comes from `GroupMembership`.
- `UserResourceBinding` is retained but scoped to creator auto-binding only. The UI for adding
  individual users as direct collaborators is removed; all shared access goes through groups.
- `pipes/access/utils.py:get_user_role_on_object` is updated to query via `GroupMembership`
  instead of `GroupResourceBinding`.
- Group detail UI gains a Role column in the member table and a role selector in the Add Member
  form.
- Collaborator panel (ConfigRecord) removes the direct-user add form. Shows only group bindings.
  Group binding rows show member count instead of role badge.
- ADR 0001 entity table updated: `AccessRole` description revised, `GroupMembership` added.


### Superuser bypass and member management (2026-12-09)

`user_has_role_on_object` returns `True` for an active superuser at every level, so no call site
needs its own superuser branch (the entity access views rely on it). Adding a member to an
`AccessGroup` takes the user's exact email (`add_group_member(group, email, role_id)`,
case-insensitive, active users only); `UserSearchView` (`access_user_search`) answers superusers
only (403 otherwise), so ordinary users cannot browse the user list. Every member table
(group detail, the catalog collaborator panels, the project access groups and roles pages, the
Settings group list and the read-only collaborators table) has an Organization column from
`UserProfile.organization`.
