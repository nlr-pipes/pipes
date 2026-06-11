# Project Runs Section on Project Overview Page

**Date:** 2026-06-11
**Status:** Approved

---

## Goal

Add a Project Runs card to the project overview page (`/project/<pk>/overview/`) that lists
all project runs associated with the project, always visible so users know the concept
exists and have a clear path to add runs.

---

## Context

- `EntityRelationship` records are now created on config submit (ADR 0004 §5a, ADR 0008).
- `project → project_run` edges carry `label='runs'`.
- `project_run → model` edges carry `label='requires'`.
- The overview page template is `pipes/family/templates/project/project-overview.html`.
- The view is `pipes/family/views/project/ProjectOverviewView.py`.

---

## Data Layer

**`ProjectOverviewView.get()`** adds `project_runs` to context via relationship traversal.
No new model or DB table needed.

```python
from django.db.models import Count
from pipes.domain.models import EntityRelationship

# Project runs via 'runs' relationship
run_entities = Entity.objects.filter(
    incoming_relationships__source=entity,
    incoming_relationships__label='runs',
).prefetch_related('versions')

# Model count per run — one bulk query
model_counts = (
    EntityRelationship.objects
    .filter(source__in=run_entities, label='requires')
    .values('source_id')
    .annotate(n=Count('id'))
)
model_count_map = {row['source_id']: row['n'] for row in model_counts}

ctx['project_runs'] = [
    {
        'entity': run,
        'meta': run.current_version.metadata if run.current_version else {},
        'model_count': model_count_map.get(run.pk, 0),
    }
    for run in run_entities.order_by('name')
]
```

---

## Template

The Project Runs card is inserted at the **top of the right column** (`col-lg-4`), above
Sources, Collaborators, and Record Info. It is **always rendered** — empty state when no
runs exist, table when runs exist.

### Card header (always shown)

```html
<div class="card-header bg-transparent border-bottom">
  <h6 class="mb-0 fw-semibold">
    <i class="fa-solid fa-list-check me-2" style="color:#0079C2;"></i>Project Runs
  </h6>
  <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">
    {{ project_runs|length }} run{{ project_runs|length|pluralize }} in this project
  </p>
</div>
```

### When `project_runs` is non-empty — table

Columns: **Name** · **Description** · **Models** · **Start** · **End** · *(link)*

```
┌──────────┬─────────────┬────────┬────────────┬────────────┬──┐
│ Name     │ Description │ Models │ Start      │ End        │  │
├──────────┼─────────────┼────────┼────────────┼────────────┼──┤
│ run_1    │ Baseline... │   2    │ 2024-02-01 │ 2024-09-30 │→ │
│ run_2    │ Full suite  │   3    │ 2024-10-01 │ 2026-11-30 │→ │
└──────────┴─────────────┴────────┴────────────┴────────────┴──┘
```

- **Name** — `meta.name` in `fw-medium`
- **Description** — `meta.description|truncatechars:60`, muted
- **Models** — `model_count`, centered
- **Start / End** — ISO datetime sliced to 10 chars (`YYYY-MM-DD`)
- **Link** — `btn btn-sm btn-outline-secondary` with `fa-arrow-up-right-from-square` icon,
  `href="#"` placeholder, `title="View project run"`

Table class: `table table-sm k-table mb-0`, font-size `0.8rem`.

### When `project_runs` is empty — empty state

```html
<div class="card-body small">
  <p class="text-muted mb-3">No project runs yet.</p>
  <a href="#" class="btn btn-sm btn-outline-secondary disabled">
    <i class="fa-solid fa-plus me-1"></i>Add Project Run
  </a>
</div>
```

Button is `disabled` (visually inert) until the project run create view is implemented.

---

## Files Changed

| Action | File |
|--------|------|
| Modify | `pipes/family/views/project/ProjectOverviewView.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/family/tests/test_project_overview_view.py` |

---

## Tests

Three test cases added to `test_project_overview_view.py`:

1. **`test_overview_shows_project_runs_table`** — submit a config with one project run and
   one model; load the overview page; assert `project_runs` context has one entry with
   correct `model_count=1`, and the run name appears in the response HTML.

2. **`test_overview_no_runs_shows_empty_state`** — submit a project-only config (no runs);
   load the overview; assert `project_runs` context is empty and the "No project runs yet."
   text appears in the HTML.

3. **`test_overview_model_count_is_correct`** — submit a config with two runs, each having
   a different number of models; assert each run's `model_count` is correct.

---

## Out of Scope

- Project run detail page (link is `href="#"` placeholder)
- Project run create view (button is `disabled` placeholder)
- Sorting or pagination of the runs table
