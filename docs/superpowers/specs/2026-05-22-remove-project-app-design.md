# Remove Project App — Design Spec

**Date:** 2026-05-22
**Status:** Approved

---

## Overview

Move all UI functionality from the `pipes.project` Django app into `pipes.domain`. Rewrite
views and templates to operate on `Entity` + `EntityVersion` rows instead of `Project` rows.
Delete the `project` app and its `pipes_projects` table entirely (no data migration — existing
`Project` rows are development data that can be discarded). Extend `registry.json` and
`ValidatorEntry` to carry an `entities` list that drives the left sidebar nav generically for
all families.

**Approach:** Clean-slate deletion — no data migration, no backwards-compat shims for the
`Project` model after this change.

---

## Part 1 — Entity Model Extension

Add two BooleanFields to `Entity` via a new migration:

```python
is_active = models.BooleanField(default=True,  verbose_name='Is Active')
is_public = models.BooleanField(default=False, verbose_name='Is Public')
```

These fields apply to every `Entity` row regardless of family or kind.

`EntityAdmin` gains `is_active` and `is_public` to `list_display` and `list_filter`.

---

## Part 2 — Registry: `entities` in `registry.json` and `ValidatorEntry`

### 2.1 `registry.json` format extension

Each family's `registry.json` gains a top-level `entities` array. Each entry describes one
entity kind the family produces, with an optional `attrs` list for metadata sub-lists
(e.g. milestones are attributes of a project entity, not entities themselves).

```json
{
  "family": "default",
  "display_name": "Default",
  "python_path": "pipes.family.contrib.default.validators.DefaultValidator",
  "is_builtin": true,
  "version": "1.0.0",
  "entities": [
    {
      "kind": "project",
      "label": "Projects",
      "icon": "fa-diagram-project",
      "attrs": [
        {"attr": "milestones", "label": "Milestones", "icon": "fa-flag"}
      ]
    },
    {"kind": "phase",    "label": "Phases",    "icon": "fa-sitemap"},
    {"kind": "model",    "label": "Models",    "icon": "fa-gear"},
    {"kind": "modelrun", "label": "Model Runs", "icon": "fa-play"},
    {"kind": "dataset",  "label": "Datasets",  "icon": "fa-database"},
    {"kind": "task",     "label": "Tasks",     "icon": "fa-list-check"}
  ]
}
```

```json
{
  "family": "ifact",
  "display_name": "IFACT",
  "python_path": "pipes.registry.ifact.validators.IfactValidator",
  "is_builtin": false,
  "version": "0.1.0",
  "entities": [
    {"kind": "usecase", "label": "Use Cases", "icon": "fa-list"},
    {"kind": "tool",    "label": "Tools",     "icon": "fa-wrench"},
    {"kind": "dataset", "label": "Datasets",  "icon": "fa-database"}
  ]
}
```

### 2.2 `ValidatorEntry` model change

Add `entities = models.JSONField(default=list, blank=True)` to `ValidatorEntry`.

`sync_validators` already reads `registry.json` and upserts `ValidatorEntry` rows. It is
updated to also write the `entities` value from the JSON file.

### 2.3 No new DB models

`entities` is a JSONField on `ValidatorEntry` — no separate `EntityKindRegistry` table needed.

---

## Part 3 — Domain Views

All views live in `pipes/domain/views/`. They are **fully generic** — no family-specific
branching inside any view. Views receive `family` and `kind` from URL kwargs or from the
`Entity` record being displayed.

### View map

| New file | Replaces | Notes |
|----------|----------|-------|
| `pipes/domain/views/EntityListView.py` | `ProjectListView.py` | Filters `Entity.objects.filter(family=family, kind=kind)` |
| `pipes/domain/views/EntityOverviewView.py` | `ProjectOverviewView.py` | Reads `entity.current_version.metadata` |
| `pipes/domain/views/EntityAccessGroupAddView.py` | `ProjectAccessGroupAddView.py` | Operates on `Entity` ContentType |
| `pipes/domain/views/EntityAccessGroupRevokeView.py` | `ProjectAccessGroupRevokeView.py` | Same logic, Entity ContentType |
| `pipes/domain/views/EntityAttributeListView.py` | `MilestoneListView.py` | Generic: collects `metadata[attr]` across accessible entities |
| `pipes/domain/views/EntityPipelineView.py` | `ProjectPipelineView.py` | Uses `EntityContextMixin` |
| `pipes/domain/views/EntityTimelineView.py` | `ProjectTimelineView.py` | Uses `EntityContextMixin` |
| `pipes/domain/views/EntityContextMixin.py` | `ProjectContextMixin.py` | Looks up `Entity` by `?k=` param |

### `EntityListView` detail

```python
class EntityListView(LoginRequiredMixin, ListView):
    model = Entity
    template_name = 'entity-list.html'
    context_object_name = 'entities'
    paginate_by = 50

    def get_queryset(self):
        family = self.kwargs['family']
        kind = self.kwargs['kind']
        qs = self._accessible_entities(self.request.user, family, kind)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(versions__metadata__name__icontains=q) |
                Q(versions__metadata__title__icontains=q) |
                Q(versions__metadata__owner__first_name__icontains=q) |
                Q(versions__metadata__owner__last_name__icontains=q)
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['family'] = self.kwargs['family']
        ctx['kind'] = self.kwargs['kind']
        ctx['q'] = self.request.GET.get('q', '')
        # Attach access_groups to each entity (bulk query, no N+1)
        # Attach validator_entry for sidebar nav
        from pipes.registry.models import ValidatorEntry
        ctx['validator_entry'] = ValidatorEntry.objects.filter(
            family=self.kwargs['family']
        ).first()
        return ctx

    def _accessible_entities(self, user, family, kind):
        # Same RBAC pattern as ProjectListView — UserResourceBinding + GroupResourceBinding
        # on Entity ContentType
```

RBAC filtering uses `UserResourceBinding` and `GroupResourceBinding` on the `Entity`
ContentType — identical to the existing pattern on `Project`.

### `EntityAttributeListView` detail

Handles milestones and any future metadata sub-list. URL: `/workspace/entities/<family>/<kind>/<attr>/`

```python
class EntityAttributeListView(LoginRequiredMixin, TemplateView):
    template_name = 'entity-attribute-list.html'

    def get_context_data(self, **kwargs):
        family = self.kwargs['family']
        kind   = self.kwargs['kind']
        attr   = self.kwargs['attr']
        entities = self._accessible_entities(family, kind)
        items = []
        for entity in entities:
            v = entity.current_version
            if not v:
                continue
            for item in v.metadata.get(attr, []):
                item['entity_pk']   = entity.pk
                item['entity_name'] = v.metadata.get('name', '')
                items.append(item)
        # Sort by 'date' key if present, else by entity_name
        ctx = {'items': items, 'family': family, 'kind': kind, 'attr': attr}
        return ctx
```

The template renders whatever keys the items have — no hardcoded field names.

### `EntityContextMixin` detail

Used by Pipeline, Timeline, and `AccessRoleListView`.

```python
class EntityContextMixin:
    def get_entity(self):
        entity_id = self.request.GET.get('k')
        if not entity_id:
            return None
        return Entity.objects.filter(pk=entity_id).first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['entity'] = self.get_entity()
        return context
```

---

## Part 4 — URLs

`pipes/domain/urls.py` (currently empty) gets all URL patterns. The root `pipes/urls.py`
switches from `include("pipes.project.urls")` to `include("pipes.domain.urls")`.

URL names are preserved exactly so no templates need URL tag changes.

```python
# pipes/domain/urls.py
urlpatterns = [
    # Entity list — driven by family + kind
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("workspace/entities/<str:family>/<str:kind>/<str:attr>/",
         EntityAttributeListView.as_view(), name="entity_attribute_list"),

    # Per-entity pages
    path("entity/<int:pk>/overview/",
         EntityOverviewView.as_view(), name="entity_overview"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),

    # Access management
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),

    # Workspace shortcuts (old project_list / milestone_list URL names kept as redirects)
    path("workspace/projects/",
         RedirectView.as_view(pattern_name='entity_list',
                              kwargs={'family': 'default', 'kind': 'project'},
                              permanent=False),
         name="project_list"),
    path("workspace/milestones/",
         RedirectView.as_view(pattern_name='entity_attribute_list',
                              kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'},
                              permanent=False),
         name="milestone_list"),
]
```

**Old URL names that go away:** `project_overview`, `project_pipeline`, `project_timeline`,
`project_access_group_add`, `project_access_group_revoke`.

**Old URL names kept as redirects:** `project_list` → `entity_list`, `milestone_list` →
`entity_attribute_list`. These allow existing bookmarks and the workspace template links to
keep working without a template sweep.

**Template updates required** (because they use the old per-entity URL names):
- `project-overview.html` → `entity_overview`
- `project-left-sidebar.html` → `entity_overview`, `entity_pipeline`, `entity_timeline`
- `milestone-list.html` → `entity_overview`
- `configs/templates/config-record-create.html` → `entity_overview`
- `workspace/templates/workspace.html` → `entity_overview`

---

## Part 5 — Templates and Static CSS

### Template location

All templates move from `pipes/project/templates/` to `pipes/domain/templates/`.

| Old name | New name | Notes |
|----------|----------|-------|
| `project-list.html` | `entity-list.html` | Context var `project` → `entity`; `project.metadata.*` → `entity.current_version.metadata.*` |
| `project-overview.html` | `entity-overview.html` | Same substitution; `project.is_active` → `entity.is_active` |
| `project-left-sidebar.html` | `entity-left-sidebar.html` | Iterates `nav_items` from context; no hardcoded kind names |
| `milestone-list.html` | `entity-attribute-list.html` | Generic; renders `items` list from `EntityAttributeListView` |
| `project-pipeline.html` | `entity-pipeline.html` | Context var `project` → `entity` |
| `project-timeline.html` | `entity-timeline.html` | Context var `project` → `entity` |
| `partials/project-collaborators.html` | `partials/entity-collaborators.html` | Generic; no project-specific content |

### Left sidebar template

The sidebar is driven entirely by context, with no family-specific branching:

```html
{# domain/templates/entity-left-sidebar.html #}
{% for item in nav_items %}
  {% if item.url_name %}
  <a href="{% url item.url_name item.family item.kind %}" class="nav-link ...">
    <i class="fa-solid {{ item.icon }}"></i>
  </a>
  {% endif %}
  {% for sub in item.attrs %}
  <a href="{% url 'entity_attribute_list' item.family item.kind sub.attr %}" class="nav-link ...">
    <i class="fa-solid {{ sub.icon }}"></i>
  </a>
  {% endfor %}
{% endfor %}
```

`nav_items` is built in `EntityOverviewView.get_context_data()` from
`ValidatorEntry.entities` for `entity.family`.

### Static CSS

`pipes/project/static/css/project.css` content (`.proj-info-table` rules) is merged into
`pipes/domain/static/css/domain.css` (currently empty). The template's
`{% static 'css/project.css' %}` reference updates to `{% static 'css/domain.css' %}`.

---

## Part 6 — External Callers Updated

| File | Change |
|------|--------|
| `pipes/workspace/views/WorkspaceView.py` | Import `Entity` from `pipes.domain.models`; filter `Entity.objects.filter(family='default', kind='project')` |
| `pipes/access/views/AccessRoleListView.py` | Import `EntityContextMixin` from `pipes.domain.views.EntityContextMixin` |
| `pipes/docs/registry.py` | Import `ProjectSchemaV1` from `pipes.family.contrib.default.schemas` (already the canonical location) |
| `pipes/configs/templates/config-record-create.html` | Update `{% url 'project_overview' %}` → `{% url 'entity_overview' %}` |
| `pipes/workspace/templates/workspace.html` | Update `{% url 'project_overview' %}` → `{% url 'entity_overview' %}` |

---

## Part 7 — Delete `pipes.project`

Once all callers are updated:

1. Remove `"pipes.project"` from `INSTALLED_APPS` in `pipes/settings/base.py`
2. Remove `include("pipes.project.urls")` from `pipes/urls.py` (already switched to domain)
3. Drop the `pipes_projects` table via a new migration on `pipes.domain`
   (or a raw `DROP TABLE` in a `RunSQL` operation — no Django app owns the table any more
   so a squash migration on `pipes.project` is not possible; use a post-delete `RunSQL`
   migration in `pipes.domain` instead)
4. Delete the `pipes/project/` directory

---

## Part 8 — Tests

- Delete `pipes/project/tests/` entirely (tests for `Project` model/views are obsolete)
- Add `pipes/domain/tests/test_entity_list_view.py` — RBAC filtering for `EntityListView`
- Add `pipes/domain/tests/test_entity_overview_view.py` — access control, collaborators context
- Add `pipes/domain/tests/test_entity_attribute_list_view.py` — milestones extraction from metadata
- Add `pipes/domain/tests/test_entity_access_group_views.py` — add/revoke group bindings on Entity
- Existing `pipes/project/tests/test_deletion_note.py` already uses `Entity` directly — move it to `pipes/domain/tests/`

---

## File Map

| File | Action |
|------|--------|
| `pipes/domain/models.py` | Modify — add `is_active`, `is_public` to `Entity` |
| `pipes/domain/migrations/0007_entity_is_active_is_public.py` | Create |
| `pipes/domain/admin.py` | Modify — add `is_active`, `is_public` to EntityAdmin |
| `pipes/registry/default/registry.json` | Modify — add `entities` array |
| `pipes/registry/ifact/registry.json` | Modify — add `entities` array |
| `pipes/registry/models.py` | Modify — add `entities = JSONField(default=list)` to `ValidatorEntry` |
| `pipes/registry/migrations/...` | Create — add `entities` field |
| `pipes/registry/management/commands/sync_validators.py` | Modify — write `entities` from JSON |
| `pipes/domain/views/__init__.py` | Modify — export all new views |
| `pipes/domain/views/EntityListView.py` | Create |
| `pipes/domain/views/EntityOverviewView.py` | Create |
| `pipes/domain/views/EntityAccessGroupAddView.py` | Create |
| `pipes/domain/views/EntityAccessGroupRevokeView.py` | Create |
| `pipes/domain/views/EntityAttributeListView.py` | Create |
| `pipes/domain/views/EntityPipelineView.py` | Create |
| `pipes/domain/views/EntityTimelineView.py` | Create |
| `pipes/domain/views/EntityContextMixin.py` | Create |
| `pipes/domain/urls.py` | Modify — add all URL patterns |
| `pipes/domain/templates/entity-list.html` | Create (from project-list.html) |
| `pipes/domain/templates/entity-overview.html` | Create (from project-overview.html) |
| `pipes/domain/templates/entity-left-sidebar.html` | Create (generic nav_items loop) |
| `pipes/domain/templates/entity-attribute-list.html` | Create (from milestone-list.html) |
| `pipes/domain/templates/entity-pipeline.html` | Create (from project-pipeline.html) |
| `pipes/domain/templates/entity-timeline.html` | Create (from project-timeline.html) |
| `pipes/domain/templates/partials/entity-collaborators.html` | Create (from project-collaborators.html) |
| `pipes/domain/static/css/domain.css` | Modify — add `.proj-info-table` CSS from project.css |
| `pipes/domain/tests/test_entity_list_view.py` | Create |
| `pipes/domain/tests/test_entity_overview_view.py` | Create |
| `pipes/domain/tests/test_entity_attribute_list_view.py` | Create |
| `pipes/domain/tests/test_entity_access_group_views.py` | Create |
| `pipes/domain/tests/test_deletion_note.py` | Move from `pipes/project/tests/` |
| `pipes/workspace/views/WorkspaceView.py` | Modify — use Entity |
| `pipes/access/views/AccessRoleListView.py` | Modify — use EntityContextMixin |
| `pipes/docs/registry.py` | Modify — import from `pipes.family.contrib.default.schemas` |
| `pipes/configs/templates/config-record-create.html` | Modify — `entity_overview` URL name |
| `pipes/workspace/templates/workspace.html` | Modify — `entity_overview` URL name |
| `pipes/settings/base.py` | Modify — remove `pipes.project` from INSTALLED_APPS |
| `pipes/urls.py` | Modify — switch to `include("pipes.domain.urls")` |
| `pipes/project/` | Delete entire directory — includes the `schemas/` shim; all callers already updated to import from `pipes.family.contrib.default.schemas` |
