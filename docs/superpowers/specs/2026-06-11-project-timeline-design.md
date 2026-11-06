# Project Timeline View — Design Spec

**Date:** 2026-06-11
**Status:** Approved

---

## 1. Overview

Rewrite `ProjectTimelineView` and `project-timeline.html` to render a proper Frappe Gantt chart with project, project run, and model bars, plus a milestones table below the chart. No dependency arrows — flat bars with color coding by entity kind.

---

## 2. URL & View

| Item | Value |
|------|-------|
| URL pattern | `project/<int:pk>/timeline/` (unchanged) |
| URL name | `entity_timeline` (unchanged) |
| View class | `ProjectTimelineView` (rewrite in place) |
| File | `pipes/family/views/project/ProjectTimelineView.py` |
| Template | `pipes/family/templates/project/project-timeline.html` |
| RBAC | `min_level=1` (Viewer) — unchanged |

---

## 3. Data Queries

Three queries, no N+1:

```python
# 1. Project entity + metadata (entity already fetched via get_object_or_404)
project_meta = entity.current_version.metadata if entity.current_version else {}

# 2. Project runs — one query with prefetch
run_entities = Entity.objects.filter(
    incoming_relationships__source=entity,
    incoming_relationships__label='runs',
).prefetch_related(
    Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
).order_by('name')

# 3. Models under all runs — one bulk query, mapped to their run
model_rels = EntityRelationship.objects.filter(
    source__in=run_entities,
    label='requires',
).select_related('target').prefetch_related(
    Prefetch('target__versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
)
# Build: {run_pk: [model_entity, ...]}
```

---

## 4. Tasks JSON Structure

Tasks are built in this order (flat list, no `dependencies` field):

1. **Project bar** — `id: 'project-<pk>'`, `name: <project name>`, `custom_class: 'gantt-bar-project'`
2. **Project run bars** — `id: 'run-<pk>'`, `name: <run name>`, `custom_class: 'gantt-bar-run'`
3. **Model bars** — `id: 'model-<pk>'`, `name: '<run name> / <model name>'`, `custom_class: 'gantt-bar-model'`

All bars use `progress: 0`. Entities missing `scheduled_start` or `scheduled_end` are skipped (no partial bars).

Date format: `YYYY-MM-DD` (first 10 chars of the ISO string from metadata).

---

## 5. Milestones

Passed as a separate context variable `milestones` — a list of dicts sorted by date:

```python
{'name': str, 'date': str (YYYY-MM-DD), 'description': str, 'is_past': bool}
```

`is_past` is `True` when `date < today`. Rendered as a table below the chart, not as Gantt bars.

---

## 6. Template

**File:** `pipes/family/templates/project/project-timeline.html`

**Static assets loaded:**
- `{% static 'css/family.css' %}`
- `{% static 'vendor/gantt/frappe-gantt.css' %}`
- Inline `<style>` for bar color overrides
- `{% static 'vendor/gantt/frappe-gantt.umd.js' %}` via `{% block extra_scripts %}`

**Breadcrumb:** `MyProject › Projects › Project(<entity.name>) › Timeline`

**Page header:** "Timeline" h4 + subtitle "Schedule for Project(<entity.name>)"

**View mode buttons** (top-right, only when `has_data`):
- Week | Month | Year
- Each calls `gantt.change_view_mode('<mode>')` — these are the exact strings in Frappe Gantt v2

**Legend** (only when `has_data`):
- Blue `#0079C2` — Project
- Green `#7DA544` — Project Run
- Bright blue `#00A3E4` — Model

**Gantt container:** `<div id="gantt-here"></div>`

**Frappe Gantt options:**
```js
{
  view_mode: 'Month',
  readonly: true,
  today_button: true,
  popup_on: 'hover',
  bar_height: 28,
  padding: 18,
  scroll_to: 'today',
}
```

**Bar color CSS** (inline `<style>` in `extra_styles`):
```css
.gantt .bar-wrapper.gantt-bar-project .bar { fill: #0079C2; }
.gantt .bar-wrapper.gantt-bar-project .bar-label { fill: #fff; }
.gantt .bar-wrapper.gantt-bar-run .bar { fill: #7DA544; }
.gantt .bar-wrapper.gantt-bar-run .bar-label { fill: #fff; }
.gantt .bar-wrapper.gantt-bar-model .bar { fill: #00A3E4; }
.gantt .bar-wrapper.gantt-bar-model .bar-label { fill: #fff; }
```

**Milestones table** (always shown, below Gantt):

Section heading: `<h6>Milestones</h6>`

Table columns: Date | Name | Description

Rows sorted by date ascending. Past rows (`is_past=True`) rendered at `opacity: 0.5`.
Empty state: `<p class="text-muted small">No milestones defined.</p>`

**Empty state (no Gantt data):**
`<p class="text-muted small">No schedule data available. Add scheduled dates and project runs to see the timeline.</p>`

---

## 7. Context Variables

| Variable | Type | Description |
|----------|------|-------------|
| `entity` | Entity | Project entity |
| `family` | str | `entity.family` |
| `kind` | str | `entity.kind` |
| `list_url` | str | `reverse('project_list')` |
| `tasks_json` | str | JSON array of task dicts |
| `has_data` | bool | True if tasks list is non-empty |
| `milestones` | list | List of milestone dicts, sorted by date |

---

## 8. Out of Scope

- Dependency arrows between bars
- Progress tracking (all bars at 0%)
- Drag-to-reschedule (readonly=True)
- Model run bars (no `scheduled_start`/`scheduled_end` on model runs in schema)
