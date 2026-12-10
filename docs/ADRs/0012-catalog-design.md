# ADR 0012 — Catalog Design

**Date:** 2026-06-23
**Updated:** 2026-06-30, 2026-07-02, 2026-07-24, 2026-07-27, 2026-07-29, 2026-07-31, 2026-08-03, 2026-10-05, 2026-10-07, 2026-10-21, 2026-10-30, 2026-11-01, 2026-11-02 (×3), 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-22, 2026-11-23 (×2), 2026-11-24, 2026-12-03, 2026-12-09, 2026-12-10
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

`CatalogItem` (in `pipes/catalog/models.py`) is one catalog's copy of one `Entity`: one row per
`(catalog, entity)`, with its own live and pending metadata copies, curation status, public
approval and archive flag. The master (`Entity` + its single `EntityVersion`) is edited in place
by the entity's owners; catalog copies change only through the curation lifecycle. The field
list, lifecycle, and fingerprinting are specified in ADR 0029 §1–§3.

`catalog.catalog_items`, `catalog_group.catalog_items` and `entity.catalog_items` are the reverse
accessors. There is no `is_public` field on the item; the catalog's `is_public` and the item's
own `approved_public` together decide anonymous visibility (ADR 0025, ADR 0029 §8).

An entity in no catalog is a master only. Its content is visible to users with an `Entity`
binding and superusers.

#### `Catalog`

`Catalog` is the access-controlled container. It carries `is_public` and is the target of
`GroupResourceBinding` and `UserResourceBinding`.

```python
class Catalog(models.Model):
    name        = CharField(max_length=256)
    description = TextField(blank=True)
    is_public   = BooleanField(default=False)
    logo        = ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True)
    created_by  = ForeignKey(User, null=True, on_delete=SET_NULL)
    created_at  = DateTimeField(auto_now_add=True)
```

`is_public=True` — all items in this catalog are visible to everyone including anonymous users.
`is_public=False` — access controlled via `GroupResourceBinding` / `UserResourceBinding` on
this `Catalog` object.

On creation, the creating user receives an `Admin` `UserResourceBinding` on the `Catalog`.

`Catalog.logo` and `CatalogGroup.logo` are optional images set by a catalog Admin through
`CatalogLogoView` (`POST /catalogs/<pk>/logo/`); they are not curated (ADR 0040). `CatalogItem`
has `logo` and `pending_logo`.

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
    logo        = ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True)
```

A `CatalogGroup` is scoped to exactly one `Catalog`. A `CatalogItem` has at most one `group`
(`CatalogItem.group`, nullable FK, `related_name='catalog_items'`), which must belong to the
item's own `catalog` (ADR 0029 §1). Items with a null `group` are displayed as ungrouped.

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

The `gsc` family validates the same two kinds against its own, stricter schemas in
`pipes/family/contrib/gsc/schemas/` instead — `tool.py` → `ToolSchema` (extends
`CatalogModelSchema`; requires `use_cases`, a 15-field boolean `maturity` block, `teams`,
`expected_scenarios`, structured `requirements`) for `catalog_model`, and
`catalog_dataset.py` → `CatalogDatasetSchema` (its `location` is `DatasetLocation | str` —
either a structured block with `system_type`/`storage_path`/`access_info`/`extra_note`, or a
plain string — not the default family's free-form `location` dict) for `catalog_dataset`.
`DatasetLocation.access_info` defaults to `""`. A config's
active family — not the `catalog_schema` value inside the config content — determines
which of these runs; `catalog_schema` is informational only.
See `example-data/catalog-models/*_gsc.toml` and
`example-data/catalog-datasets/*_gsc.{toml,yaml}` for examples that validate under `gsc`
(the non-`_gsc` files in those directories validate under `default` only).

---

### 4. Validators

Two thin sub-validators, each a `BaseValidator` subclass:

- `CatalogModelValidator` — `SCHEMA_CLASS = CatalogModelSchema`
- `CatalogDatasetValidator` — `SCHEMA_CLASS = CatalogDatasetSchema`

`DefaultValidator` dispatches to these when `kind='catalog_model'` or `kind='catalog_dataset'`.
No context required — catalog validation is purely per-item Pydantic validation. Config data
keys are `catalog_models` (array) and `catalog_datasets` (array). At least one item required;
validation is fail-fast per item.

The `gsc` family's `GscValidator` dispatches the same two kinds to its own sub-validators —
`CatalogToolValidator` (`SCHEMA_CLASS = ToolSchema`) and `CatalogDatasetValidator`
(`SCHEMA_CLASS = gsc.schemas.catalog_dataset.CatalogDatasetSchema`) — in
`pipes/family/contrib/gsc/validators/`, under the same `catalog_models` / `catalog_datasets`
data keys.

---

### 5. Config Intake

Catalog masters are created via the existing config intake flow (see ADR 0005). Config
submission creates masters only; it never attaches an item to a catalog (ADR 0029 §4).

**Web path (`ConfigRecordUpdateView`):**
- `context_kind='catalog_model'` or `context_kind='catalog_dataset'` set at create time
- No anchor entity — `_resolve_intake_context` returns `(None, kind)` for catalog kinds
- The config context panel shows "Config for Model Catalog" / "Config for Dataset Catalog"
- The submit button label is "Submit to Catalog"
- On submit, `_ingest_catalog_items()` creates entities and marks the record `SUBMITTED`, then
  redirects to that kind's list page (`mycatalog_model_list` / `mycatalog_dataset_list`)

**REST API path (`ConfigSubmitAPI` at `POST /api/config/submit/`):**
- Accepts `kind` (`catalog_model` or `catalog_dataset`) and `family`. A `catalog` field is
  rejected with an error (`catalog_param_removed`).
- Returns `{"config_id": ..., "entities": [...pks], "message": "..."}` with `201`, where the
  listed pks identify the created master entities.

**Shared helper `_ingest_catalog_items(validator, record, kind, family, user)`:**
- Lives in `pipes/config/views/ConfigRecordUpdateView.py`, imported by `ConfigSubmitAPI`
- Per validated item: creates `Entity`, one `EntityVersion` (v1), and an Admin
  `UserResourceBinding` for the submitting user on the entity
- Adds all created entities to the `ConfigRecord.entities` M2M

A catalog Admin adds a master to a catalog afterwards (`CatalogItemAddView`, ADR 0029 §3).

---

### 6. Access Control

Both `Catalog` and `CatalogGroup` are RBAC targets via `GroupResourceBinding`. Access to a
catalog copy resolves against the item's own scope: its `group` (or the catalog's
`CatalogUngroupedScope` when ungrouped), the parent `Catalog`, and, for the master, bindings on
the underlying `Entity` (`UserResourceBinding` publisher auto-binding, `GroupResourceBinding`).
Curation rights come from `user_can_curate_item` (`pipes/catalog/helpers/visibility.py`); master
rights from `user_can_see_master` / `user_can_edit_master` (ADR 0029 §7). Catalog roles grant
nothing on a master.

| Binding | Meaning |
|---------|---------|
| `UserResourceBinding(user, Catalog, role=Admin)` | Auto-created on catalog creation |
| `GroupResourceBinding(group, Catalog)` | Grants group members access to all items in the catalog; role from `GroupMembership.role` |
| `GroupResourceBinding(group, CatalogGroup)` | Grants group members edit access to items in that group only; does not affect visibility |
| `GroupResourceBinding(group, Entity)` | Grants group members access to the item directly, independent of catalog membership; managed via the "Manage" button on the item detail page |

The master pages (`CatalogMasterDetailView`, `mycatalog_model_master` / `mycatalog_dataset_master`)
show a Collaborators card with an Admin-only "Manage" button opening `#itemAccessModal`, backed by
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

Adding an item to a catalog, and archiving, restoring or removing one, require **Admin (level 5)**
on the `Catalog` (ADR 0029 §7). (Admin's level is 5, not 4 — ADR 0020 inserts
a **Curator** role at level 4 between Editor and Admin, for catalog curation only; see that
ADR for the role and for `user_can_curate`, a separate exact-match check that governs
curation-status changes without using this `>=`-based role resolution.)

`CatalogGroup` bindings are managed via Django Admin (`GroupResourceBinding` with
`content_type=cataloggroup`).

---

### 7. Visibility

Item visibility is defined per viewer class (anonymous, logged-in catalog viewer, RBAC-bound
viewer, curator/admin) over each `CatalogItem` row's live copy, pending copy and archived flag.
It is specified in ADR 0029 §8 and implemented in `pipes/catalog/helpers/visibility.py`
(`live_items`, `status_visible_items`, `archived_items`, `visible_masters`). Catalog-level
discoverability is `get_visible_catalogs()` in `pipes/catalog/helpers/utils.py`: public catalogs,
bindings on the `Catalog`, and bindings on any of its `CatalogGroup`s or its
`CatalogUngroupedScope`, resolved back to the parent `Catalog`.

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

`MyCatalogView` (`catalog_space`, anonymous access allowed for public catalogs):

**Context passed to template:**

| Key | Value |
|-----|-------|
| `recent_catalog_models` | 5 most recent live `CatalogItem` of kind `catalog_model` visible to the viewer |
| `recent_catalog_datasets` | Same for `catalog_dataset` |
| `total_models` | Count of visible model copies |
| `total_datasets` | Count of visible dataset copies |
| `total_catalogs` | Count of catalogs the viewer can see (`get_visible_catalogs`) |
| `recent_catalogs` | 5 most recent of those catalogs, shown first under Recent Activities |

---

### 9. Catalog Detail Page

A `Catalog` Manage page (`/catalogs/<pk>/manage/`) renders items organized by `CatalogGroup`:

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

Items with no `group` appear in an "Ungrouped" section.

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

`CatalogModelListView` at `/catalog/models/` (`mycatalog_model_list`) and
`CatalogDatasetListView` at `/catalog/datasets/` (`mycatalog_dataset_list`) render a "Configs in
Flight" section (ADR 0026) and an Inventory section. Inventory rows are built by
`pipes/catalog/helpers/list_entries.py:build_list_entries`: one row per master the viewer can see,
with a status chip per visible catalog copy (logged in), or one row per public catalog copy
(anonymous). Content and search are specified in ADR 0029 §9. List/grid toggle via `?view=`
(default list); `?q=` searches the master's metadata for entity-bound viewers and a visible
copy's live metadata otherwise.

---

### 11. CatalogBrowseView (`/catalogs/<pk>/`)

`CatalogBrowseView` — anonymous-reachable for public catalogs (ADR 0025), visibility gate via
`get_visible_catalogs(request.user)`. Template: `catalog-browse.html`. Both right sidebar and
(for anonymous users) left sidebar are hidden; the catalog left sidebar is shown for logged-in
users.

- **Context:** `catalog`, `groups_with_items` (list of `{group, items}` dicts ordered by
  `order, name`), `ungrouped_items`, `has_items` (bool — true if any items exist across all
  groups and ungrouped), `is_admin`, `view_mode`, `right_sidebar_hidden=True`
- **`view_mode`:** `'grid'` default, `'list'` via `?view=list`; invalid values fall back to `'grid'`
- **`?q=`:** filters items in-memory by the stringified live metadata — matches any live metadata field across both grouped and ungrouped items. Status-only rows never match on metadata.
- **Breadcrumb:** `Catalogs → [catalog.name] → Browse`; catalog name links to `catalog_detail`
  for admins only (plain text for non-admins)
- **Page header:** avatar + catalog name + Public/Private badge (left); list/grid
  toggle + admin-only Actions dropdown (right); Actions dropdown contains
  "Manage Catalog" item (links to `catalog_detail`)
- **Groups:** each rendered with `border-left: 3px solid #0079C2` left rail; only groups with
  items are shown (`{% if gd.items %}` guard); ungrouped items rendered last under "Other Items"
  with a grey left rail; empty state ("This catalog has no items yet.") shown when `has_items` is
  false
- **List view:** per section (`partials/browse-list-table.html`); Name (linked), Kind badge,
  Type, Status (curation stage badge), Public (Approved Public or "–"), Description. Status
  and Public are hidden from anonymous visitors. Fixed column widths; every cell is one line
  truncated with an ellipsis, full text in its tooltip
- **Grid view:** per item: avatar, name (linked), kind badge, description snippet (truncated 100 chars)
- **Item links:** `mycatalog_model_detail` and `mycatalog_dataset_detail` (both take the `CatalogItem` pk)
- No editing, access management, or collaborator UI

### 12. Detail Views

`CatalogItemDetailView` serves `/catalog/models/<pk>/` (`mycatalog_model_detail`) and
`/catalog/datasets/<pk>/` (`mycatalog_dataset_detail`), where `<pk>` is the `CatalogItem` id. It
shows the status stepper, "What's next" guidance, live and pending copies, the master-changed
notice, and History (ADR 0029 §9). Metadata renders in a `k-detail-table` built
**schema-driven**: section layout is derived at request time from whichever Pydantic schema class
actually validated the item's metadata (`CatalogModelSchema` under `default`, `ToolSchema` under
`gsc`), not hardcoded per field name. `CatalogMasterDetailView`
(`/catalog/models/master/<entity_pk>/`) shows the master's content and the "Versions" table (the master first, then one row per catalog copy: version name, catalog, last updated).
Breadcrumbs: Catalog / Models / Model[pk] and Catalog / Datasets / Dataset[pk].

**Schema-driven rendering** (`pipes/family/helpers/metadata_display.py`,
`build_metadata_sections(meta, schema_class)`):
- `schema_class` is resolved per-request via `pipes.family.utils.get_catalog_schema_class(family,
  kind)`, which reads `CATALOG_KIND_VALIDATORS` on the family's own validator class
  (`DefaultValidator.CATALOG_KIND_VALIDATORS = {'catalog_model': CatalogModelValidator,
  'catalog_dataset': CatalogDatasetValidator}`; `GscValidator` overrides it to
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
- A field whose nested-model annotation is a union with `str` (e.g. GSC's
  `location: DatasetLocation | str`) renders as a `<dl>`-style row list when the stored value is
  a dict, or as a single block when it validated as the plain-string branch — both paths go
  through the existing recursive `nested_value` filter.
- `{{ meta.description }}` is rendered through `|to_display_text` (list pages) or an `|is_list`
  branch that loops and renders one `<p>` per paragraph (detail page headers — excluded from the
  schema-driven table since it's shown there), because `catalog_model.description` is `str`
  under `default` but `list[str]` under GSC's `ToolSchema` — printing it directly would show a
  raw Python list repr for GSC entries.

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
- **My Items** — Models (→ `mycatalog_model_list`); Datasets (→ `mycatalog_dataset_list`)
- **Settings** — Access Groups (→ `mycatalog_access_group_list`), Access Roles (→ `mycatalog_access_role_list`)

There is no "Sources" entry — `mycatalog_model_list`/`mycatalog_dataset_list` each render a "Configs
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

### 17. CatalogDetailView (`/catalogs/<pk>/manage/`)

Visible to users who can see the catalog via `get_visible_catalogs()`.
Single-column layout of flat blocks (square corners, no shadows, no hover lift), each a heading
followed directly by its own containers, with 3rem between blocks. Top to bottom: a header (name,
Public/Private status pill, the description clamped to two lines, Browse / Examples / Actions
buttons; Actions, Admin only, holds Change Visibility, which opens the same confirm modal as the
Visibility row's button, and Delete Catalog); **Catalog
Info**; the curation overview (ADR 0029 §9); Grouped Items; Ungrouped Items; Archived. Catalog Info
holds Name and Description (editable inputs for Admin), Visibility (the current Public/Private
status pill plus a one-line explanation; Admin gets a "Make Private" or "Make Public" button),
Created and Last updated (`created_by`/`created_at`/`updated_by`/`updated_at`), and, for Admins
and plain viewers, the **Catalog-level Collaborators** access bar
(`partials/manage-access-bar.html`, ADR 0022 §1).

**Visibility modal** (`#catalogVisibilityModal`, Admin): titled "Make this catalog private?" or
"Make this catalog public?", it shows the current and resulting visibility side by side and
explains who gains or loses access (the public direction carries the internet-exposure
warning). Its form posts the opposite of the current value as a hidden `is_public`; there are
no radio buttons.
The Comments card is commented out in the template (temporarily hidden by product decision,
not deleted) and `_catalog_comments_context()` is left wired for when it is reinstated.

`Catalog.updated_by`/`Catalog.updated_at` (`auto_now`) are stamped by `CatalogUpdateView.post()`
on every save — both the main `catalog-edit-form` autosave and the Visibility modal's form
POST to the same view, so either path refreshes Catalog Info's "Last updated" row.

`is_admin` is set via `collaborators_context` (see ADR 0003) — which includes the superuser
check. The add-item picker lists the masters the Admin can see (ADR 0029 §7). Breadcrumb: `Catalogs / Catalog[pk]`.

**Admin edit flow:** `<form id="catalog-edit-form">` wraps only the Catalog Info table; group
ids, group names and group assignment inputs elsewhere on the page join it through
`form="catalog-edit-form"`, so no access-panel form nests inside it. Catalog name/description
blur, group rename blur, add group and remove group auto-save via `fetch` (AJAX POST to
`catalog_update`). There is no manual Save button; a "Saving… / Saved" status shows in the
Catalog Info header and next to Add Catalog Group. Adding and removing items goes through the
item picker and the remove dialogs, which are separate forms.

**Group section layout:** Each group is its own bordered container (`.manage-section`) under the Grouped Items heading. Its header bar holds the group name (an inline-editable input for Admin, auto-saved on blur), the item count, and, for Admin, **Add Items** (opens the item picker for that group) and **Remove Group**, both borderless buttons that show a border on hover or focus. The body is the item card grid, or a one-line empty message. The section's "Group-level Access" bar sits at the bottom (ADR 0022 §1). After the last group, Admins see a dashed "new group" container of the same shape (`#add-group-row`): a name input, "0 items", and **Add Catalog Group** (Enter also adds), which saves and reloads so the new group gets its own container. The Ungrouped Items heading is followed by one container of the same shape ("Items not in any group", with its count, Add Items, and an "Ungrouped-level Access" bar). Item cards use the Browse card size and the Browse status badges (`partials/browse-status-badges.html`): curation status above Approved Public, or "–" when not approved; Pending update, Master changed, Archived and Master retired markers sit on a row below.

**Left column section names:** "Ungrouped Items" (items with no group) and one section per group. Item cards show name, kind, stage badge and description. The Kind label renders the family-aware singular label (`kind_labels_singular.catalog_model` / `kind_labels_singular.catalog_dataset`, e.g. GSC's "Tool" for `catalog_model`) rather than the hardcoded kind name — same convention in the item-picker modal.

**Collaborators:** the catalog-wide access bar inside Catalog Info, rendered by `partials/manage-access-bar.html` around `partials/curation-section-access.html` (`modal_key="catalog-wide"`, ADR 0022 §1). `CatalogDetailView.get()` calls `collaborators_context(request, catalog)` and merges the result into the page context.

**Comments card:** Shows catalog-level discussion comments via `_catalog_comments_context()`. The card header (icon + "Comments" title, `#f8f9fa` background) wraps the shared `comments/_panel.html` partial. The partial renders `id="catalog-comments-panel"` — HTMX swaps this entire `div` on add/edit/delete. Contributor+ can post; edit is author-only + Contributor+; Viewer role sees a lock message. Superuser sees a delete (soft) action per comment; author sees an edit action. Max `Comment.content` length is 2000 characters. `Comment.updated_at` nullable — `· edited` marker shown with tooltip when set. The template includes quote-reply buttons, inline edit toggle, blockquote rendering (gray left-border blocks), and a delete confirmation modal. `{{ comment.content }}` is NEVER rendered with `|safe` — all rendering goes through JavaScript `escapeHtml()` and `innerHTML` assignment.

### 18. CatalogUpdateView (`POST /catalogs/<pk>/update/`)

Admin-only (403 otherwise). Commits all edits in one transaction: catalog metadata update,
group deletions (items moved to ungrouped), group renames, new group creation, and group
assignment of existing items (`CatalogItem.group`). It never adds or removes items. When called via AJAX (`X-Requested-With: XMLHttpRequest`), returns
`{"ok": true}` JSON instead of redirecting. When called via normal form POST, redirects to
`catalog_detail/<pk>/` with success flash message.

---

## URL Structure

```
GET       /catalog-space/                        → MyCatalogView (landing page)            (catalog_space)
GET       /catalogs/                           → CatalogListView                         (catalog_list)
GET/POST  /catalogs/create/                    → CatalogCreateView                       (catalog_create)
GET       /catalogs/<pk>/                      → CatalogBrowseView                       (catalog_browse)
GET       /catalogs/<pk>/manage/               → CatalogDetailView                       (catalog_detail)
POST      /catalogs/<pk>/delete/              → CatalogDeleteView                       (catalog_delete)
POST      /catalogs/<pk>/update/               → CatalogUpdateView                       (catalog_update)
POST      /catalogs/<pk>/access/add/                        → CatalogAccessGroupAddView               (catalog_access_group_add)
POST      /catalogs/<pk>/access/<gid>/revoke/               → CatalogAccessGroupRevokeView            (catalog_access_group_revoke)
POST      /catalogs/<pk>/groups/<cgid>/access/add/          → CatalogGroupAccessGroupAddView          (catalog_group_access_group_add)
POST      /catalogs/<pk>/groups/<cgid>/access/<gid>/revoke/ → CatalogGroupAccessGroupRevokeView       (catalog_group_access_group_revoke)
POST      /catalogs/<pk>/comments/add/                     → CatalogCommentAddView                  (catalog_comment_add)
POST      /catalogs/comments/<comment_pk>/edit/            → CatalogCommentEditView                 (catalog_comment_edit)
POST      /catalogs/comments/<comment_pk>/delete/          → CatalogCommentDeleteView               (catalog_comment_delete)
GET       /catalog/models/                     → CatalogModelListView                    (mycatalog_model_list)
GET       /catalog/models/<pk>/                → CatalogItemDetailView                   (mycatalog_model_detail)
GET       /catalog/datasets/                   → CatalogDatasetListView                  (mycatalog_dataset_list)
GET       /catalog/datasets/<pk>/              → CatalogItemDetailView                   (mycatalog_dataset_detail)
GET       /catalog/{models,datasets}/master/<entity_pk>/        → CatalogMasterDetailView  (mycatalog_*_master)
GET/POST  /catalog/{models,datasets}/master/<entity_pk>/edit/   → CatalogMasterEditView    (mycatalog_*_master_edit)
POST      /catalog/{models,datasets}/master/<entity_pk>/delete/ → CatalogMasterDeleteView  (mycatalog_*_master_delete)
POST      /catalog/items/<pk>/action/          → CatalogItemActionView                   (catalog_item_action)
POST      /catalogs/<pk>/items/add/            → CatalogItemAddView                      (catalog_item_add)
POST      /catalogs/<pk>/items/<item_pk>/remove/  → CatalogItemRemoveView                (catalog_item_remove)
POST      /catalogs/<pk>/items/<item_pk>/restore/ → CatalogItemRestoreView               (catalog_item_restore)
```

There is no standalone `/catalog/configs/*` route — config creation/editing for catalog-bound
records goes through `mycatalog_model_config_record_*` / `mycatalog_dataset_config_record_*` (ADR 0026),
and `mycatalog_model_list`/`mycatalog_dataset_list` surface those records inline in a "Configs in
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

Per-catalog items, the lifecycle (Curation Required → In Curation → Version Curated, plus the
Approved Public flag), the live/pending copies, and the single edit surface per object are
specified in **ADR 0029 §1–§9**. ADR 0016 and ADR 0020 cover the curation form and the Curator
role. Curation status lives on `CatalogItem.status`.

**Curation role:** a dedicated **Curator** `AccessRole` (level 4, between Editor and Admin)
grants the ability to change an item's status within a specific catalog or `CatalogGroup` —
checked by an exact-match role+binding function (`user_can_curate`/`user_can_curate_group`/
`user_can_curate_ungrouped`, resolved per item by `user_can_curate_item`), never satisfied by
holding Admin. Curator is assigned through the unified Collaborators panel (ADR 0021).

**Metadata editing:** the master is edited at `mycatalog_*_master_edit` by `Entity`-bound
Editor+ users; a catalog's pending copy is edited on the catalog item page by a Curator. The
legacy `/catalog/models/<pk>/edit/` and `/catalogs/<catalog_pk>/items/<pk>/curate/` URLs are
served by `CatalogLegacyRedirectView`.

**Badge colors:** `curation_required` grey (`#626D72`), `in_curation` blue (`#0079C2`),
`version_curated` green (`#7DA544`).

---

## Consequences

- `CatalogItem` has no `is_public` field; `is_public` lives on `Catalog`
- `Catalog` model: `name`, `description`, `is_public`, `created_by`, `created_at`, `updated_by`, `updated_at` (`auto_now`); its items are `catalog.catalog_items`
- `CatalogGroup` model: `catalog` FK, `name`, `description`, `order`; its items are `group.catalog_items` (each item has at most one group)
- `GroupResourceBinding` and `UserResourceBinding` target `Catalog`, not individual `CatalogItem` entities
- Adding items to a catalog requires Admin on the `Catalog`
- `_ingest_catalog_items()` creates masters only
- Visibility rules live in `pipes/catalog/helpers/visibility.py` (ADR 0029 §8)
- An entity in no catalog is a master only, visible to `Entity`-bound users and superusers
- `CatalogGroup` is an RBAC target via `GroupResourceBinding`; group-level bindings grant curation rights over the items whose `group` it is
- `catalog_model` and `catalog_dataset` kinds registered in `registry.json` for both `default` and `gsc` families; run `sync_families` at deploy time
- `ConfigSubmitAPI` rejects a `catalog` field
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
