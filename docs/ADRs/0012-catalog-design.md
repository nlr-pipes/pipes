# ADR 0012 — Catalog Design

**Date:** 2026-06-23
**Updated:** 2026-06-30, 2026-07-02, 2026-07-24, 2026-07-27, 2026-07-29, 2026-07-31, 2026-08-03, 2026-10-05, 2026-10-07, 2026-10-21, 2026-10-30, 2026-11-01, 2026-11-02 (×3), 2026-11-05, 2026-11-06, 2026-11-09
**Status:** Accepted

---

## Context

PIPES needs a catalog — a persistent, access-controlled registry of published models and
datasets that exist independently of any specific project. Catalog items are standalone:
no project hierarchy, no parent context, no relationships between items. Users can publish
catalog items from a config file and browse/discover them from the `/catalog/` landing page.

Access management for flat catalog items is solved via `Catalog` containers — named,
access-controlled groupings that items belong to. Visibility is determined at the `Catalog`
level, not the item level. Items in no catalog are unlisted.

---

## Decision

### 1. Models

#### `CatalogItem`

`CatalogItem` (in `pipes/catalog/models.py`) is a versioned, immutable snapshot linking a
specific `EntityVersion` to the catalog at publication time.

```python
class CatalogItem(models.Model):
    entity         = ForeignKey('domain.Entity', on_delete=CASCADE)
    entity_version = ForeignKey('domain.EntityVersion', on_delete=PROTECT)
    note       = TextField(blank=True)
    created_at = DateTimeField(auto_now_add=True)
    created_by = ForeignKey(User, null=True, on_delete=SET_NULL)

    class Meta:
        ordering = ['-created_at']
```

No `is_public` or `catalog_version` fields. Visibility is determined entirely by the `Catalog`(s)
the item belongs to. Re-publishing an entity with updated metadata creates a new `EntityVersion`
and a new `CatalogItem` pointing to it — versioning is handled by `EntityVersion`, not here.

Items in no `Catalog` are unlisted: accessible only to their publisher (via `UserResourceBinding`)
and superusers.

#### `Catalog`

`Catalog` is the access-controlled container. It carries `is_public` and is the target of
`GroupResourceBinding` and `UserResourceBinding`.

```python
class Catalog(models.Model):
    name        = CharField(max_length=256)
    description = TextField(blank=True)
    is_public   = BooleanField(default=False)
    items       = ManyToManyField(CatalogItem, blank=True, related_name='catalogs')
    created_by  = ForeignKey(User, null=True, on_delete=SET_NULL)
    created_at  = DateTimeField(auto_now_add=True)
```

`is_public=True` — all items in this catalog are visible to everyone including anonymous users.
`is_public=False` — access controlled via `GroupResourceBinding` / `UserResourceBinding` on
this `Catalog` object.

On creation, the creating user receives an `Admin` `UserResourceBinding` on the `Catalog`.

#### `CatalogGroup`

`CatalogGroup` is an organization grouping within a `Catalog`. It is an RBAC target via
`GroupResourceBinding` — access groups can be bound to a `CatalogGroup` to grant edit
permissions scoped to that group's items, independent of other groups in the same catalog.

```python
class CatalogGroup(models.Model):
    catalog     = ForeignKey(Catalog, on_delete=CASCADE, related_name='groups')
    name        = CharField(max_length=256)
    description = TextField(blank=True)
    order       = PositiveIntegerField(default=0)
    items       = ManyToManyField(CatalogItem, blank=True, related_name='catalog_groups')
```

A `CatalogGroup` is scoped to exactly one `Catalog`. A `CatalogItem` can belong to multiple
`CatalogGroup`s within the same catalog (M2M). If an item is in a `CatalogGroup`, it must also
be in the parent `Catalog.items` — enforced at the application layer.

Items in `Catalog.items` but in no `CatalogGroup` are displayed as ungrouped.

CatalogGroup-level RBAC affects **editability only**, not visibility. Visibility is still
determined at the `Catalog` level (see § 7). Bindings on `CatalogGroup` are managed via the
same unified **Collaborators panel** used everywhere else (ADR 0021) — a "Group Collaborators"
button per group section on the catalog detail page opens a Bootstrap modal with the standard
`collaborators.html` partial scoped to that `CatalogGroup`. The panel offers both "+ New Group"
(`CatalogGroupCollaboratorCreateView`, POST `/catalogs/<pk>/groups/<cgid>/access/create/`) and
"Attach Existing Group" (`CatalogGroupAccessGroupAddView`, POST
`/catalogs/<pk>/groups/<cgid>/access/add/`); `CatalogGroupAccessGroupRevokeView` (POST
`/catalogs/<pk>/groups/<cgid>/access/<gid>/revoke/`) unbinds a group entirely, and
`CatalogGroupCollaboratorMemberView` (POST `/catalogs/<pk>/groups/<cgid>/access/<gid>/members/
add|<uid>/remove|<uid>/role/`) edits the membership (add/remove/role) of any group already bound
to that `CatalogGroup`, inline, without leaving the page. Every one of these views checks Admin
against the parent `Catalog` (CatalogGroup has no independent ownership) — the membership views
additionally re-validate that the target group is actually bound to this specific `CatalogGroup`
before allowing any change. `is_admin` is overridden in context post-`collaborators_context` call.
The panel also shows, read-only, which members hold Curator on the parent `Catalog`
(`collaborators_context`'s `catalog_wide_curators` key) since a catalog-wide Curator can also
curate this group's items (ADR 0020 §1, ADR 0021 §3).

---

### 2. Catalog Entity Kinds

Two kinds registered in `registry.json` for all families:

| `kind` | label | label_plural |
|--------|-------|-------------|
| `catalog_model` | Model | Models |
| `catalog_dataset` | Dataset | Datasets |

These use the same `Entity` / `EntityVersion` infrastructure as all other kinds. No
`EntityRelationship` rows are created for catalog items.

---

### 3. Schemas

Catalog schemas live in `pipes/family/contrib/default/schemas/`:

- `catalog_model.py` → `CatalogModelSchema`: `catalog_schema`, `schema_version`, `name`,
  `display_name`, `type`, `description`, `requirements`, `other`
- `catalog_dataset.py` → `CatalogDatasetSchema`: `name`, `display_name`, `description`,
  `version`, `data_format`, `location`, `weather_years`, `model_years`, `units`,
  `scenarios`, `sensitivities`, `temporal_info`, `spatial_info`, `source_code`,
  `relevant_links`, `resource_url`, `schema_info`, `other`

Both use `extra="allow"` via `ConfigDict(protected_namespaces=())`.

The `ifac` family validates the same two kinds against its own, stricter schemas in
`pipes/family/contrib/ifac/schemas/` instead — `tool.py` → `ToolSchema` (extends
`CatalogModelSchema`; requires `use_cases`, a 15-field boolean `maturity` block, `teams`,
`expected_scenarios`, structured `requirements`) for `catalog_model`, and
`catalog_dataset.py` → `CatalogDatasetSchema` (its `location` is `DatasetLocation | str` —
either a structured block with `system_type`/`storage_path`/`access_info`/`extra_note`, or a
plain string — not the default family's free-form `location` dict) for `catalog_dataset`.
`DatasetLocation.access_info` defaults to `""`. A config's
active family — not the `catalog_schema` value inside the config content — determines
which of these runs; `catalog_schema` is informational only.
See `example-data/catalog-models/*_ifac.toml` and
`example-data/catalog-datasets/*_ifac.{toml,yaml}` for examples that validate under `ifac`
(the non-`_ifac` files in those directories validate under `default` only).

---

### 4. Validators

Two thin sub-validators, each a `BaseValidator` subclass:

- `CatalogModelValidator` — `SCHEMA_CLASS = CatalogModelSchema`
- `CatalogDatasetValidator` — `SCHEMA_CLASS = CatalogDatasetSchema`

`DefaultValidator` dispatches to these when `kind='catalog_model'` or `kind='catalog_dataset'`.
No context required — catalog validation is purely per-item Pydantic validation. Config data
keys are `catalog_models` (array) and `catalog_datasets` (array). At least one item required;
validation is fail-fast per item.

The `ifac` family's `IfacValidator` dispatches the same two kinds to its own sub-validators —
`CatalogToolValidator` (`SCHEMA_CLASS = ToolSchema`) and `CatalogDatasetValidator`
(`SCHEMA_CLASS = ifac.schemas.catalog_dataset.CatalogDatasetSchema`) — in
`pipes/family/contrib/ifac/validators/`, under the same `catalog_models` / `catalog_datasets`
data keys.

---

### 5. Config Intake

Catalog items are created via the existing config intake flow (see ADR 0005):

**Web path (`ConfigRecordUpdateView`):**
- `context_kind='catalog_model'` or `context_kind='catalog_dataset'` set at create time
- No anchor entity — `_resolve_intake_context` returns `(None, kind)` for catalog kinds
- The config context panel shows "Config for Model Catalog" / "Config for Dataset Catalog"
- The submit button label changes to "Submit to Catalog"
- Optional `catalog` param (Catalog pk) — if provided and user has Editor+ on that Catalog,
  created items are added to `Catalog.items` immediately; otherwise items are unlisted
- On submit, `_ingest_catalog_items()` creates entities and catalog items, marks the record
  `SUBMITTED`, and redirects to `/catalog/`

**REST API path (`ConfigSubmitAPI` at `POST /api/config/submit/`):**
- Accepts `kind` param (`catalog_model` or `catalog_dataset`), `family` param, optional
  `catalog` param (Catalog pk)
- Returns `{"config_id": ..., "catalog_items": [...pks], "message": "..."}` with `201`

**Shared helper `_ingest_catalog_items(validator, record, kind, family, user, catalog=None)`:**
- Lives in `pipes/config/views/ConfigRecordUpdateView.py`, imported by `ConfigSubmitAPI`
- Per validated item: creates `Entity`, `EntityVersion` (v1), `CatalogItem`,
  `UserResourceBinding` (Admin) for submitting user on the entity
- If `catalog` provided and user has Editor+ on it: adds items to `Catalog.items`
- Adds all created entities to `ConfigRecord.entities` M2M

---

### 6. Access Control

Both `Catalog` and `CatalogGroup` are RBAC targets via `GroupResourceBinding`. Role resolution
for a `CatalogItem` is performed by `get_user_role_on_catalog_item(user, catalog_item)` in
`pipes/catalog/utils.py`, which returns the highest `AccessRole` across all sources:

1. `GroupResourceBinding` on any `CatalogGroup` containing the item (group-scoped edit)
2. `GroupResourceBinding` on any parent `Catalog` containing the item (catalog-wide access)
3. `UserResourceBinding` on the underlying `Entity` (publisher auto-binding)
4. `GroupResourceBinding` on the underlying `Entity`

| Binding | Meaning |
|---------|---------|
| `UserResourceBinding(user, Catalog, role=Admin)` | Auto-created on catalog creation |
| `GroupResourceBinding(group, Catalog)` | Grants group members access to all items in the catalog; role from `GroupMembership.role` |
| `GroupResourceBinding(group, CatalogGroup)` | Grants group members edit access to items in that group only; does not affect visibility |
| `GroupResourceBinding(group, Entity)` | Grants group members access to the item directly, independent of catalog membership; managed via the "Manage" button on the item detail page |

The item detail pages (`CatalogModelDetailView`/`CatalogDatasetDetailView`) show a Collaborators
card with an Admin-only "Manage" button opening `#itemAccessModal`, backed by
`EntityAccessGroupAddView`/`EntityAccessGroupRevokeView` (binding target: the underlying `Entity`,
same views already used elsewhere in the domain app). This item-level panel is on `Entity`, not
`Catalog`/`CatalogGroup`, so it keeps the simple attach/detach form (no "+ New Group" action, no
inline membership editing) — ADR 0021's unified-panel redesign applies to `Catalog` and
`CatalogGroup` only.

Binding/unbinding a group on a `Catalog` or `CatalogGroup`, and editing the membership (add
member, remove member, change role) of any group already bound there, both happen through the
same Collaborators panel and are both gated identically on resource-admin
(`user_has_role_on_object(user, resource, min_level=5)`) — not on the group's own
internal-admin status. See ADR 0003 §"Access Groups UI" and ADR 0021 for the panel's two
explicit actions ("+ New Group" / "Attach Existing Group") and the inline membership editing.

Adding items to a catalog or catalog group requires **Editor (level 3) or Admin (level 5)**
on that catalog or group. Deleting a catalog item requires **Admin (level 5)** on the item's
group, parent catalog, or underlying entity. (Admin's level is 5, not 4 — ADR 0020 inserts
a **Curator** role at level 4 between Editor and Admin, for catalog curation only; see that
ADR for the role and for `user_can_curate`, a separate exact-match check that governs
curation-status changes without using this `>=`-based role resolution.)

`CatalogGroup` bindings are managed via Django Admin (`GroupResourceBinding` with
`content_type=cataloggroup`).

---

### 7. Visibility (`get_visible_catalog_items`)

A `CatalogItem` is visible to a user if any of the following:

1. It belongs to a `Catalog` with `is_public=True`
2. The user has a `UserResourceBinding` on any `Catalog` containing it
3. The user has a `GroupResourceBinding` (via membership) on any `Catalog` containing it
4. The user has a `GroupResourceBinding` (via membership) on any `CatalogGroup` or
   `CatalogUngroupedScope` belonging to a `Catalog` containing it — resolved back to the
   parent `Catalog`, the same way `get_visible_catalogs()` resolves catalog-level
   visibility (§10); a section-scoped grant (e.g. Curator on one `CatalogGroup`) sees
   every item in that catalog, not only the items in that specific section, since §6's
   "CatalogGroup-level RBAC affects editability only, not visibility" still applies —
   visibility is resolved at the `Catalog` level regardless of which binding grants it
5. The user has a direct `UserResourceBinding` on the underlying `Entity` (publisher auto-binding)
6. The user has a `GroupResourceBinding` (via membership) on the underlying `Entity`
7. The user is a superuser

Items belonging to no `Catalog` are unlisted (only conditions 5-7 apply).

---

### 7a. ConfigRecord ↔ Entity Group Binding Mirror

For a `ConfigRecord` whose `context_kind` is `catalog_model` or `catalog_dataset`, granting or
revoking a group's `GroupResourceBinding` on either side of the relationship mirrors onto the
other:

- Adding/revoking a group on the `ConfigRecord` (via `ConfigRecordAccessGroupAddView`/`RevokeView`)
  applies the same change to every `Entity` in `record.entities` (there can be more than one —
  a single catalog config can ingest several items in one submit).
- Adding/revoking a group on an `Entity` (via `EntityAccessGroupAddView`/`RevokeView`) applies the
  same change to every `ConfigRecord` referencing that entity with `context_kind` in
  `('catalog_model', 'catalog_dataset')` (via `entity.configs`).

Both directions share `mirror_group_binding_add(group, resources)` /
`mirror_group_binding_revoke(group, resources)` in `pipes/access/utils.py`. The mirror only
applies to catalog-kind configs; other `context_kind` values (`project`, `model`, `task`, etc.)
are unaffected. Each side's own `last_admin_check` still gates its own resource independently
before any mirroring happens.

---

### 8. Catalog Landing Page (`/catalog/`)

`CatalogView` (anonymous access allowed for public catalogs):

**Context passed to template:**

| Key | Value |
|-----|-------|
| `recent_catalog_models` | 5 most recent visible `CatalogItem` with `entity__kind='catalog_model'` |
| `recent_catalog_datasets` | Same for `entity__kind='catalog_dataset'` |
| `total_models` | Count of visible model items |
| `total_datasets` | Count of visible dataset items |
| `total_entries` | Sum of above |

---

### 9. Catalog Detail Page

A `Catalog` detail page (`/catalog/<pk>/`) renders items organized by `CatalogGroup`:

```
[Catalog: NLR Energy Models]

Group: Capacity Expansion Models    (order=1)
  - ReEDS
  - TEMOA

Group: Production Cost Models       (order=2)
  - PLEXOS

Ungrouped
  - Some Dataset
```

Items in `Catalog.items` but in no `CatalogGroup` appear in an "Ungrouped" section.

---

### 10. Catalog Container List View (`/catalogs/`)

`CatalogListView` — authenticated-only (`LoginRequiredMixin`). Template: `catalog-list.html`.

- Visibility: `get_visible_catalogs(user)` — public catalogs + `UserResourceBinding`/`GroupResourceBinding` on `Catalog` + `GroupResourceBinding` on any of the catalog's `CatalogGroup`s or its `CatalogUngroupedScope` (resolved back to the parent `Catalog`, since a section-scoped grant — e.g. Curator on one `CatalogGroup` — must make the catalog itself discoverable here, on `CatalogDetailView`, and on `CatalogBrowseView`, not just reachable by typing the `CatalogDetailView` URL directly) + superuser sees all
- Each catalog annotated with `total_items` (Count distinct) and `total_groups` (Count distinct) via queryset `annotate()`
- List/grid toggle via `?view=` param; default `'list'`
- List view: Name, Description, Visibility, Items, Groups, Created by, Created columns
- Grid view: avatar, name, description, visibility badge, footer stats
- Breadcrumb: single "Catalogs" active item (no parent link)
- Catalog name/card links to `catalog_browse` (not `catalog_detail`)

### 11. Model and Dataset List Views

`CatalogModelListView` at `/catalog/models/` — "Model Catalog" heading, list/grid toggle (default list), `?type=` server-side filter. List view columns: Name, Type badge, Description, Created — no Status column, since this page is catalog-agnostic and curation status is per-catalog (ADR 0020 §4). `?q=` searches the full `entity_version.metadata` dict stringified (matches any field).

`CatalogDatasetListView` at `/catalog/datasets/` — "Dataset Catalog" heading, list/grid toggle (default list), `?format=` filter by `data_format`. List view columns: Name, Format badge, Description, Version, Created — no Status column, same reason. `?q=` searches the full `entity_version.metadata` dict stringified (matches any field).

Both views use `get_visible_catalog_items(user, kind)` from `pipes/catalog/utils.py`. View mode preserved across filter, clear-filter, and empty-state navigation links.

---

### 11. CatalogBrowseView (`/catalogs/<pk>/browse/`)

`CatalogBrowseView` — authenticated-only (`LoginRequiredMixin`), visibility gate via
`get_visible_catalogs(request.user)`. Template: `catalog-browse.html`. Both right sidebar and
(for anonymous users) left sidebar are hidden; the catalog left sidebar is shown for logged-in
users.

- **Context:** `catalog`, `groups_with_items` (list of `{group, items}` dicts ordered by
  `order, name`), `ungrouped_items`, `has_items` (bool — true if any items exist across all
  groups and ungrouped), `is_admin`, `view_mode`, `right_sidebar_hidden=True`
- **`view_mode`:** `'grid'` default, `'list'` via `?view=list`; invalid values fall back to `'grid'`
- **`?q=`:** filters items in-memory by `str(entity_version.metadata).lower()` — matches any metadata field across both grouped and ungrouped items
- **Breadcrumb:** `Catalogs → [catalog.name] → Browse`; catalog name links to `catalog_detail`
  for admins only (plain text for non-admins)
- **Page header:** avatar + catalog name + Public/Private badge (left); list/grid
  toggle + admin-only Actions dropdown (right); Actions dropdown contains
  "Manage Catalog" item (links to `catalog_detail`)
- **Groups:** each rendered with `border-left: 3px solid #0079C2` left rail; only groups with
  items are shown (`{% if gd.items %}` guard); ungrouped items rendered last under "Other Items"
  with a grey left rail; empty state ("This catalog has no items yet.") shown when `has_items` is
  false
- **List view:** per section; Name (linked), Kind badge, Description (truncated 120 chars)
- **Grid view:** per item: avatar, name (linked), kind badge, description snippet (truncated 100 chars)
- **Item links:** `catalog_model_detail` and `catalog_dataset_detail` (both take `item.pk`)
- No editing, access management, or collaborator UI

### 12. Detail Views

`CatalogModelDetailView` at `/catalog/models/<pk>/` — page header with avatar + `[kind] title`
+ visibility badge (derived from any containing `Catalog`) + Back button (`history.back()` with
fallback to `catalog_model_list`) + Admin-only Actions dropdown (delete).
Left col: `k-detail-table` built **schema-driven** — section layout is derived at request time
from whichever Pydantic schema class actually validated the item's metadata
(`CatalogModelSchema` under `default`, `ToolSchema` under `ifac`), not hardcoded per field name.
`CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` works identically for
`CatalogDatasetSchema` (per-family). Right col: Sources/Collaborators/Record Info.
Breadcrumbs: Catalog / Models / Model[pk] and Catalog / Datasets / Dataset[pk].

**Schema-driven rendering** (`pipes/family/common/metadata_display.py`,
`build_metadata_sections(meta, schema_class)`):
- `schema_class` is resolved per-request via `pipes.family.utils.get_catalog_schema_class(family,
  kind)`, which reads `CATALOG_KIND_VALIDATORS` on the family's own validator class
  (`DefaultValidator.CATALOG_KIND_VALIDATORS = {'catalog_model': CatalogModelValidator,
  'catalog_dataset': CatalogDatasetValidator}`; `IfacValidator` overrides it to
  `{'catalog_model': CatalogToolValidator, 'catalog_dataset': CatalogDatasetValidator}`) and returns
  that sub-validator's `SCHEMA_CLASS`. This is the exact class that validated the metadata, so
  the detail page can never drift from what submission actually accepted.
- Walking `schema_class.model_fields` in **declared order**, each field is classified purely
  from its type annotation (nested Pydantic model, `list[Model]`, `Model | str` union, plain
  `dict`, or scalar) — a nested-model/list-of-models/dict field gets its own section (title =
  the field name); every scalar and list-of-scalar field is collected into one shared "details"
  section, in schema order. `name`/`display_name`/`description` are excluded structurally
  (already shown in the page header). No field name or family name appears anywhere in this
  logic or in either detail template — adding a field to any schema (either family, or a new
  family) changes what the page shows automatically, no template change needed.
- Without a resolvable `schema_class` (e.g. an entity's `family` was removed from the registry
  since it was created — `get_catalog_schema_class` catches `Family.DoesNotExist` and returns
  `None`), the same function falls back to classifying each key already present in the metadata
  dict by its *runtime value's* shape, so the page still renders every value it actually has.
- A field whose nested-model annotation is a union with `str` (e.g. IFAC's
  `location: DatasetLocation | str`) renders as a `<dl>`-style row list when the stored value is
  a dict, or as a single block when it validated as the plain-string branch — both paths go
  through the existing recursive `nested_value` filter.
- `{{ meta.description }}` is rendered through `|to_display_text` (list pages) or an `|is_list`
  branch that loops and renders one `<p>` per paragraph (detail page headers — excluded from the
  schema-driven table since it's shown there), because `catalog_model.description` is `str`
  under `default` but `list[str]` under IFAC's `ToolSchema` — printing it directly would show a
  raw Python list repr for IFAC entries.

**Back button pattern:** `<a href="#" onclick="history.length > 1 ? history.back() : location.href='<fallback>'; return false;">`. Returns user to whichever page they came from (catalog browse, model/dataset listing, catalog detail, etc.) without requiring any linking page to pass a `?back=` param.

---

### 13. CatalogDeleteView (`POST /catalogs/<pk>/delete/`)

Admin-only (403 otherwise). Deletes the `Catalog` and redirects to `catalog_list`. The delete
action is triggered from a confirmation modal on `catalog-detail.html` (Actions dropdown →
"Delete Catalog").

---

### 14. Left Sidebar

`catalog-left-sidebar.html` sections:
- **My Catalog** — Catalogs (→ `catalog_list`)
- **My Items** — Models (→ `catalog_model_list`); Datasets (→ `catalog_dataset_list`)
- **Settings** — Access Groups (→ `mycatalog_access_group_list`), Access Roles (→ `mycatalog_access_role_list`)

There is no "Sources" entry — `catalog_model_list`/`catalog_dataset_list` each render a "Configs
in Flight" section inline (ADR 0026), so there is no separate catalog-section config list page to
link to.

### 15. Catalog Access Roles Page (`/catalog/roles/`)

`AccessRoleListView` detects `section='catalog'` from the URL prefix and renders
`catalog_role_groups` instead of `project_groups`. One card per `Catalog` the user has
any binding on, with a table showing:
- Catalog-level rows: scope "Catalog", bound access group name, user's membership role, role description
- CatalogGroup-level rows (indented under the same card): scope = catalog group name, bound access group, role, description

See ADR 0003 § My Roles for the full context data structure.

### 16. CatalogCreateView (`/catalogs/create/`)

Any authenticated user can create a catalog. Fields: `name` (required), `description`. No
`is_public` checkbox on this form — every catalog is created with `is_public=False`; making a
catalog public goes through a separate catalog publishing workflow (not yet defined). On POST
success: creates `Catalog`, creates `UserResourceBinding(user, catalog, role=Admin)` for creator,
redirects to `catalog_detail/<pk>/`. Breadcrumb: `Catalogs / New Catalog`.

### 17. CatalogDetailView (`/catalogs/<pk>/`)

Visible to users who can see the catalog via `get_visible_catalogs()`.
Two-column layout. Left col: Catalog Info card (read-only) + **Items** card + **Groups** card
(both editable for Admin, read-only for others). Right col, top to bottom: Collaborators card
(HTMX, via `CatalogAccessGroupAddView` / `CatalogAccessGroupRevokeView`), Record Info card
(`created_by`/`created_at`/`updated_by`/`updated_at`), Visibility card (Admin toggle), Notify
Curators card (Admin). The Comments card is commented out in the template (temporarily hidden
by product decision, not deleted) and `_catalog_comments_context()` is left wired for when it
is reinstated. All right-column card headers use `background-color:#f8f9fa` (light gray) with
`py-2` padding for visual consistency.

`Catalog.updated_by`/`Catalog.updated_at` (`auto_now`) are stamped by `CatalogUpdateView.post()`
on every save — both the main `catalog-edit-form` autosave and the dedicated Visibility form
POST to the same view, so either path refreshes Record Info's "Last updated" fields.

`is_admin` is set via `collaborators_context` (see ADR 0003) — which includes the superuser
check. The item picker is a Bootstrap modal with client-side JS search over `all_visible_items`
loaded at page load. Breadcrumb: `Catalogs / Catalog[pk]`.

**Admin edit flow (Items & Groups cards):** A single `<form id="catalog-edit-form">` wraps both
the Items card and the Groups card. Every edit action (add item, remove item, add group, remove
group, group name blur) auto-saves via `fetch` (AJAX POST to `catalog_update`) immediately after
the DOM change. There is no manual Save button. The form carries hidden inputs for catalog
metadata so metadata is preserved through every auto-save.

**Group section layout:** Each group is rendered as a left-rail section (`border-left: 3px solid #0079C2`, no border box). The group header row contains an editable group name input (auto-saves on blur) and two buttons: **Group Collaborators** (opens per-group collaborators modal) and **Remove**. Per-group `CatalogGroupAccessGroupAddView` / `CatalogGroupAccessGroupRevokeView` are used for HTMX add/revoke inside the modal.

**Left column card names:** "Ungrouped Items" (items not in any group) and "Grouped Items" (all groups and their items). Both tables use columns: Name, Kind, Status, Description (+ action button for admins). The Kind column renders the family-aware singular label (`kind_labels_singular.catalog_model` / `kind_labels_singular.catalog_dataset`, e.g. IFAC's "Tool" for `catalog_model`) rather than the hardcoded kind name — same convention in the item-picker modal.

**Collaborators card:** Displays grouped collaborator table (Group | Name+Org | Role) identical to the config-record-update page pattern (see ADR 0003). Creator row pinned first with a Creator badge. "Manage" button (Admin only) opens `#catalogAccessModal` (`modal-xl`). On modal close, Alpine.js `changed` flag triggers `window.location.reload()`. `collaboratorGranted` custom event auto-closes the modal after a successful grant. `CatalogDetailView.get()` calls `collaborators_context(request, catalog)` and merges the result into the page context.

**Comments card:** Shows catalog-level discussion comments via `_catalog_comments_context()`. The card header (icon + "Comments" title, `#f8f9fa` background) wraps the shared `comments/_panel.html` partial. The partial renders `id="catalog-comments-panel"` — HTMX swaps this entire `div` on add/edit/delete. Contributor+ can post; edit is author-only + Contributor+; Viewer role sees a lock message. Superuser sees a delete (soft) action per comment; author sees an edit action. Max `Comment.content` length is 2000 characters. `Comment.updated_at` nullable — `· edited` marker shown with tooltip when set. The template includes quote-reply buttons, inline edit toggle, blockquote rendering (gray left-border blocks), and a delete confirmation modal. `{{ comment.content }}` is NEVER rendered with `|safe` — all rendering goes through JavaScript `escapeHtml()` and `innerHTML` assignment.

### 18. CatalogUpdateView (`POST /catalogs/<pk>/update/`)

Admin-only (403 otherwise). Commits all edits in one transaction: catalog metadata update,
group deletions (items moved to ungrouped), group renames, new group creation, item M2M
reconciliation. When called via AJAX (`X-Requested-With: XMLHttpRequest`), returns
`{"ok": true}` JSON instead of redirecting. When called via normal form POST, redirects to
`catalog_detail/<pk>/` with success flash message.

---

## URL Structure

```
GET       /catalog/                            → CatalogView (landing page)              (catalog)
GET       /catalogs/                           → CatalogListView                         (catalog_list)
GET/POST  /catalogs/create/                    → CatalogCreateView                       (catalog_create)
GET       /catalogs/<pk>/                      → CatalogDetailView                       (catalog_detail)
GET       /catalogs/<pk>/browse/              → CatalogBrowseView                       (catalog_browse)
POST      /catalogs/<pk>/delete/              → CatalogDeleteView                       (catalog_delete)
POST      /catalogs/<pk>/update/               → CatalogUpdateView                       (catalog_update)
POST      /catalogs/<pk>/access/add/                        → CatalogAccessGroupAddView               (catalog_access_group_add)
POST      /catalogs/<pk>/access/<gid>/revoke/               → CatalogAccessGroupRevokeView            (catalog_access_group_revoke)
POST      /catalogs/<pk>/groups/<cgid>/access/add/          → CatalogGroupAccessGroupAddView          (catalog_group_access_group_add)
POST      /catalogs/<pk>/groups/<cgid>/access/<gid>/revoke/ → CatalogGroupAccessGroupRevokeView       (catalog_group_access_group_revoke)
POST      /catalogs/<pk>/comments/add/                     → CatalogCommentAddView                  (catalog_comment_add)
POST      /catalogs/comments/<comment_pk>/edit/            → CatalogCommentEditView                 (catalog_comment_edit)
POST      /catalogs/comments/<comment_pk>/delete/          → CatalogCommentDeleteView               (catalog_comment_delete)
GET       /catalog/models/                     → CatalogModelListView (?type= filter)    (catalog_model_list)
GET       /catalog/models/<pk>/                → CatalogModelDetailView                  (catalog_model_detail)
GET       /catalog/datasets/                   → CatalogDatasetListView (?format= filter) (catalog_dataset_list)
GET       /catalog/datasets/<pk>/              → CatalogDatasetDetailView                (catalog_dataset_detail)
```

There is no standalone `/catalog/configs/*` route — config creation/editing for catalog-bound
records goes through `myproject_config_record_create`/`_update` (`?kind=catalog_model|catalog_dataset`),
and `catalog_model_list`/`catalog_dataset_list` surface those records inline in a "Configs in
Flight" section (ADR 0026).

### 19. Catalog Comments

Catalog-level comments use the same `Comment` model (via `ContentType` + `object_id`) as config
comments. The `Catalog` model carries a `GenericRelation(Comment)` field for cascade-delete only
— no migration needed.

**`_catalog_comments_context(catalog, user)`** (in `pipes/catalog/views/CatalogCommentAddView.py`):
Queries `Comment` objects filtered by `ContentType(Catalog)` + `object_id=catalog.pk` +
`is_removed=False`, ordered by `created_at`. Returns `{catalog, comments, is_admin, is_contributor, can_edit}`.
`CatalogDetailView.get()` imports and calls this helper, merging the result into context.

**`CatalogCommentAddView`** (POST `/catalogs/<pk>/comments/add/`, `catalog_comment_add`):
- Requires login (`LoginRequiredMixin`) and Contributor+ role (`min_level=2`)
- Validates `comment_content` is non-empty and `≤ 2000` characters
- On success: creates `Comment(user, catalog, content)`, re-renders the shared `comments/_panel.html`
  partial (panel id `catalog-comments-panel`) via HTMX swap
- On error: re-renders the panel with `comment_error` and `comment_draft` in context (preserves draft text)

**`CatalogCommentEditView`** (POST `/catalogs/comments/<pk>/edit/`, `catalog_comment_edit`):
- Requires login; author-only + Contributor+ (`min_level=2`); superusers cannot edit others' comments
- Looks up comment with `content_type=ct` filter (IDOR guard)
- Only sets `Comment.updated_at` when content actually changes (no-op save skipped)
- On error: re-renders panel with `comment_error`, `edit_draft`, and `editing_pk` (int) in context

**`CatalogCommentDeleteView`** (POST `/catalogs/comments/<pk>/delete/`, `catalog_comment_delete`):
- Requires login; soft-deletes (`is_removed=True`); Admin only (`min_level=4`) / superuser-UI-only
- Looks up comment with `content_type=ct` filter (IDOR guard)
- Fetches parent `Catalog` via `comment.object_id`, checks admin against it
- Re-renders shared `comments/_panel.html` via HTMX swap

**Template partial** (`pipes/comments/templates/comments/_panel.html`):
Shared with config surface. Panel id `catalog-comments-panel` is the HTMX swap target. The
modal `#deleteCommentModal` uses JS to set `hx-post` on the form based on `data-comment-pk`.
`renderCommentBodies()` runs on every partial render to convert plain-text `> ` quote lines to
styled blockquote blocks and `**author** wrote:` lines to attribution headers. `comment.updated_at`
nullable — `· edited` marker shown with tooltip when set. `{{ comment.content }}` is NEVER
rendered with `|safe` — all rendering goes through JavaScript `escapeHtml()` and `innerHTML`.

### 20. Curation Lifecycle

See **ADR 0016** (`docs/ADRs/0016-catalog-curation.md`) and **ADR 0020**
(`docs/ADRs/0020-catalog-curator.md`) for the full specification.

Curation status is per-catalog, tracked exclusively on `CatalogCurationItem` (keyed on
`(catalog, item)`). `CatalogItem` carries no status of its own — it is just the published
record (entity, entity version, creator, note).

| Value | Label | Meaning |
|-------|-------|---------|
| `uncurated` | Uncurated | Default when an item is added to a catalog — not yet reviewed |
| `in_curation` | In Curation | Curator has begun reviewing |
| `curated` | Curated | Approved and visible to all eligible users, in this catalog |

An item that belongs to no `Catalog` at all has no `CatalogCurationItem` row and is never
visible under curated-only visibility rules, even to its own publisher via an entity-level
binding (ADR 0020 §4).

**Curation role:** a dedicated **Curator** `AccessRole` (level 4, between Editor and
Admin) grants the ability to change an item's status within a specific catalog or
`CatalogGroup` — checked by an exact-match role+binding function (`user_can_curate`/
`user_can_curate_group`), never satisfied by holding Admin. Curator is assigned through the
same unified Collaborators panel used for every other role on a `Catalog`/`CatalogGroup`,
managed by that resource's Admin (ADR 0021).

**Visibility:** `get_visible_catalog_items(user, kind, curated_only=True, catalog=None)`
filters against `CatalogCurationItem`. Pass `catalog=<Catalog>` for per-catalog filtering;
omit it for OR-across-catalogs visibility (catalog-agnostic pages). Pass
`curated_only=False` to see all statuses (admin use only). `CatalogView` (landing page)
always uses `curated_only=True`.

**Metadata edit page:** `CatalogItemEditView` at `GET/POST /catalog/models/<pk>/edit/`
(`catalog_model_edit`) and `/catalog/datasets/<pk>/edit/` (`catalog_dataset_edit`).
Admin-only (403 otherwise). POST saves `EntityVersion.metadata` in place (no new version
row) — metadata-only, does not touch curation status. Entry point: "Edit" in the Actions
dropdown on the detail pages (Admin only).

**Curation status page:** `CatalogItemCurateView` at
`GET/POST /catalogs/<catalog_pk>/items/<pk>/curate/`. Requires the exact-match Curator
check for that catalog. Saves `CatalogCurationItem.status`/`.note`/`.curated_by`/
`.curated_at`. Reached from the catalog's own Manage page
(`/catalogs/<pk>/`, `CatalogDetailView`), not from the metadata edit page.

**Rejection is implicit:** items that are not advanced to `curated` remain `uncurated` or
`in_curation` and are not visible to non-admin users. No explicit rejected state.

**Badge colors:** `uncurated` grey (`#626D72`), `in_curation` blue (`#0079C2`), `curated`
green (`#7DA544`). Shown only on pages with a single catalog in context (ADR 0020 §4).

---

## Consequences

- `CatalogItem` table has no `is_public` or `catalog_version` fields; `is_public` lives on `Catalog`
- `Catalog` model: `name`, `description`, `is_public`, `items` M2M → `CatalogItem`, `created_by`, `created_at`, `updated_by`, `updated_at` (`auto_now`)
- `CatalogGroup` model: `catalog` FK, `name`, `description`, `order`, `items` M2M → `CatalogItem`; scoped to one catalog; item can appear in multiple groups within same catalog
- `GroupResourceBinding` and `UserResourceBinding` target `Catalog`, not individual `CatalogItem` entities
- Adding items to a catalog requires Editor+ on the `Catalog`
- `_ingest_catalog_items()` takes an optional `catalog` param
- `get_visible_catalog_items()` visibility query joins through `Catalog`
- Items in no `Catalog` are unlisted — visible only to publisher and superusers
- `CatalogGroup` is an RBAC target via `GroupResourceBinding`; group-level bindings grant edit access to items in that group; enforced at application layer that group items are a subset of catalog items
- `catalog_model` and `catalog_dataset` kinds registered in `registry.json` for both `default` and `ifac` families; run `sync_families` at deploy time
- `ConfigSubmitAPI` accepts optional `catalog` param (default: no catalog)
- All catalog templates use `kind_labels.catalog_model` / `kind_labels.catalog_dataset` for family-aware labels
- `catalog.css` independent stylesheet; includes `.k-detail-table` rules

## Addendum: Visibility control is radio buttons, and `is_public` has two independent POST paths

`catalog-detail.html`'s Visibility card (Admin-only) renders Private/Public as two radio
inputs (`name="is_public"`, values `"private"`/`"public"`) rather than an auto-submitting
toggle checkbox, with a warning that making the catalog public exposes every curated and
`approved_public` item in it to anyone on the internet (ADR 0025), and a single "Make
Public"/"Make Private" button whose label tracks the selected radio.
`CatalogUpdateView.post()` reads `is_public = request.POST.get('is_public') == 'public'` —
an exact-match check against the radio's own value, not the checkbox convention
(`'on'`/absent) the view previously read.

**Two separate `<form>`s on the same page both POST to `catalog_update`:** the dedicated
visibility form above, and `catalog-edit-form` — the page's main item/group-editing form,
submitted both on manual save and via `autoSave()`'s background `fetch()` whenever an item
or group changes. Each form carries its *own* hidden `is_public` input, since only one of
the two forms is ever submitted per action and each must independently preserve the
catalog's current visibility if the admin isn't touching it in that particular submission.
Both hidden/radio inputs render the exact same `"public"`/`"private"` value for the current
`catalog.is_public` state — **this was the source of a real bug**: when the visibility
control was redesigned from checkbox to radio, `catalog-edit-form`'s hidden input was left
behind rendering the old checkbox convention
(`{% if catalog.is_public %}<input ... value="on">{% endif %}`), so adding or removing an
item on an already-public catalog submitted `is_public=on` — a value
`CatalogUpdateView.post()`'s new `== 'public'` check doesn't recognize — silently flipping
the catalog to private on every item edit. Fixed by rendering the same
`"public"`/`"private"` value unconditionally
(`<input type="hidden" name="is_public" value="{% if catalog.is_public %}public{% else %}private{% endif %}">`),
matching the visibility form's own radios exactly. A template-level regression test
(`test_catalog_detail_view.py`) asserts the rendered hidden input's literal value against
`catalog.is_public`, specifically to catch a future redesign of either form drifting out of
sync with the other or with the view's expected POST value again.
