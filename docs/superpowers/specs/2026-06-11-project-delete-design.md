# Project Deletion Design

**Date:** 2026-06-11
**Status:** Approved

---

## Goal

Add a project deletion flow that: (1) shows a confirmation modal listing all descendant
entities grouped by kind in separate tables, (2) deletes the project and all descendants
atomically, (3) writes a deletion note to affected `ConfigRecord`s, (4) shows that note
on the config record page and removes the "Go to Project" button.

---

## Context

- `downstream(entity)` in `pipes/domain/utils.py` uses a PostgreSQL recursive CTE to
  fetch all descendants in one query — use this for both the confirmation modal and deletion.
- `EntityRelationship` uses `PROTECT` on both `source` and `target` FKs — relationships
  must be deleted before entities.
- The existing `pre_delete` signal on `Entity` writes a deletion note to `ConfigRecord`
  when `entities.count() == 1`. This logic breaks when deleting a whole subgraph at once
  (count > 1 throughout). A new branch handles the project entity case.
- `get_kind_label(family, kind, plural=True)` in `pipes/family/utils.py` resolves the
  display label for a kind (e.g. `"project_run"` → `"Project Runs"`).
- `ConfigRecord.note` is currently not rendered in `config-record-create.html`.

---

## Files Changed

| Action | File |
|--------|------|
| Create | `pipes/family/views/project/ProjectDeleteView.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/config/signals.py` |
| Modify | `pipes/config/templates/config-record-create.html` |
| Create | `pipes/family/tests/test_project_delete_view.py` |

---

## Section 1: Signal fix — deletion note for project-level deletes

`pipes/config/signals.py` — add `_write_deletion_note_on_configs_force` and update
`handle_entity_pre_delete_for_configs`:

```python
def _write_deletion_note_on_configs_force(entity):
    """Write deletion note to all linked ConfigRecords immediately (no count check)."""
    note = f"Project '{entity.name}' and all related entities deleted on {timezone.now().date()}"
    affected = entity.config_records.filter(status=ConfigRecord.Status.SUBMITTED)
    affected.update(note=note)


def handle_entity_pre_delete_for_configs(sender, instance, **kwargs):
    if instance.kind == 'project':
        _write_deletion_note_on_configs_force(instance)
    else:
        _write_deletion_note_on_configs(instance)
```

The `_write_deletion_note_on_configs_force` uses `.update()` (single SQL query) rather
than iterating — efficient regardless of how many config records reference the project.

---

## Section 2: ProjectDeleteView

**URL:** `POST /project/<pk>/delete/`
**URL name:** `project_delete`
**Access:** Admin only (`min_level=4`). Non-admins get 403.

### GET — confirmation modal data

The view is not a standalone page. The GET data is passed via context to the overview
page template, which renders the modal. `ProjectOverviewView` passes the descendants
grouped by kind when the user is an Admin:

```python
# In ProjectOverviewView.get(), after existing context:
if ctx.get('is_admin'):
    descendants = downstream(entity)  # single CTE query
    # Resolve kind labels in one bulk query
    family_kinds = {
        (fk.family, fk.kind): fk.label_plural
        for fk in FamilyKind.objects.filter(family=entity.family)
    }
    descendants_by_kind = {}
    for d in descendants.select_related():
        label = family_kinds.get((d.family, d.kind), d.kind)
        meta = d.current_version.metadata if d.current_version else {}
        descendants_by_kind.setdefault(label, []).append({
            'name': d.name,
            'family': d.family,
            'description': (meta.get('description') or '')[:60],
        })
    ctx['descendants_by_kind'] = descendants_by_kind
```

`descendants_by_kind` is an ordered dict keyed by kind label plural
(e.g. `"Project Runs"`, `"Models"`, `"Teams"`), each value a list of entity dicts.

### POST — deletion

```python
class ProjectDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied

        with transaction.atomic():
            descendants = downstream(entity)
            all_entity_ids = list(descendants.values_list('pk', flat=True)) + [entity.pk]

            # Delete all relationships in one query (PROTECT requires this first)
            EntityRelationship.objects.filter(
                Q(source_id__in=all_entity_ids) | Q(target_id__in=all_entity_ids)
            ).delete()

            # Delete children first, then the project — signals fire per entity
            descendants.delete()
            entity.delete()  # pre_delete signal writes note to ConfigRecord here

        messages.success(request, f'Project "{entity.name}" and all related entities deleted.')
        return redirect(reverse('project_list'))
```

Signal fires on `entity.delete()` → `handle_entity_pre_delete_for_configs` →
`_write_deletion_note_on_configs_force` → bulk `.update(note=...)` on all linked configs.

---

## Section 3: UI — Delete button and confirmation modal

### Delete button (project-overview.html)

Added to the page header, after the status badges, visible only to admins:

```html
{% if is_admin %}
<button type="button" class="btn btn-outline-danger btn-sm ms-3"
        data-bs-toggle="modal" data-bs-target="#deleteProjectModal">
  <i class="fa-solid fa-trash me-1"></i>Delete Project
</button>
{% endif %}
```

### Confirmation modal

Triggered by the button above. Uses `modal-dialog-scrollable` for large entity lists.

```
┌──────────────────────────────────────────────────────────┐
│ ⚠ Delete Project                          [×]            │
├──────────────────────────────────────────────────────────┤
│ Are you sure you want to delete                          │
│ "solar_integration_study"?                               │
│ This action cannot be undone.                            │
│                                                          │
│ The following entities will also be permanently deleted: │
│                                                          │
│ Project Runs (2)                                         │
│ ┌──────────┬────────────┬───────────────────────────┐    │
│ │ Name     │ Family     │ Description               │    │
│ │ run_1    │ default    │ Baseline phase...         │    │
│ │ run_2    │ default    │ Full scenario suite...    │    │
│ └──────────┴────────────┴───────────────────────────┘    │
│                                                          │
│ Models (3)                                               │
│ ┌──────────┬────────────┬───────────────────────────┐    │
│ │ Name     │ Family     │ Description               │    │
│ │ reeds    │ default    │ ReEDS capacity expansion  │    │
│ │ ...      │ ...        │ ...                       │    │
│ └──────────┴────────────┴───────────────────────────┘    │
│                                                          │
│ Teams (2)                                                │
│ ┌──────────┬────────────┬───────────────────────────┐    │
│ │ Name     │ Family     │ Description               │    │
│ │ reeds_t… │ default    │ ReEDS modeling team       │    │
│ └──────────┴────────────┴───────────────────────────┘    │
│                                                          │
│                              [Cancel]  [Delete Project]  │
└──────────────────────────────────────────────────────────┘
```

The modal renders `{% for label, entities in descendants_by_kind.items %}` — one table
per kind. Each table uses `table table-sm k-table` at `font-size:0.8rem`. If
`descendants_by_kind` is empty (no child entities), no tables are shown and the body just
reads "This action cannot be undone."

The Delete Project button submits a `POST` form to `project_delete`:

```html
<form method="post" action="{% url 'project_delete' entity.pk %}">
  {% csrf_token %}
  <button type="submit" class="btn btn-danger">
    <i class="fa-solid fa-trash me-1"></i>Delete Project
  </button>
</form>
```

---

## Section 4: Config record page — note banner

In `config-record-create.html`, after the page header block, add a dismissible warning
banner when `record.note` is set:

```html
{% if record.note %}
<div class="alert alert-warning alert-dismissible fade show d-flex align-items-start gap-2 mb-4" role="alert">
  <i class="fa-solid fa-triangle-exclamation mt-1 flex-shrink-0"></i>
  <div>
    <strong>Project deleted:</strong> {{ record.note }}
  </div>
  <button type="button" class="btn-close ms-auto" data-bs-dismiss="alert"></button>
</div>
{% endif %}
```

The "Go to Project" button already uses `linked_entity` from the view context:
```python
ctx['linked_entity'] = record.entities.filter(kind='project').first()
```
Since the project entity is deleted, this returns `None` → button is automatically hidden.
No template change needed for the button.

---

## Section 5: URLs

Add to `pipes/family/urls.py`:

```python
from pipes.family.views import ProjectDeleteView

path("project/<int:pk>/delete/",
     ProjectDeleteView.as_view(), name="project_delete"),
```

And export `ProjectDeleteView` from `pipes/family/views/project/__init__.py` and
`pipes/family/views/__init__.py`.

---

## Tests

**`pipes/family/tests/test_project_delete_view.py`:**

1. `test_delete_requires_admin` — viewer gets 403
2. `test_delete_unauthenticated_redirects` — 302
3. `test_delete_removes_project_and_descendants` — post as admin; assert project, runs, models, teams all deleted
4. `test_delete_removes_relationships` — assert no `EntityRelationship` rows remain for deleted entities
5. `test_delete_writes_note_to_config_record` — assert `ConfigRecord.note` is set after deletion
6. `test_delete_redirects_to_project_list` — assert redirect to `project_list`
7. `test_overview_shows_delete_button_for_admin` — GET overview; assert delete button in HTML
8. `test_overview_hides_delete_button_for_viewer` — GET overview as viewer; assert no delete button

---

## Out of Scope

- Undo / soft delete
- Partial deletion (deleting individual project runs or models via this flow)
- Deletion of `CatalogEntry` records (blocked by `PROTECT` on `EntityVersion` — if a catalog entry exists, deletion of the entity will fail; this is the correct behavior per ADR 0004 §12)
