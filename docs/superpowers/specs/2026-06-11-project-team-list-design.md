# Project Team List Page — Design Spec

**Date:** 2026-06-11
**Status:** Approved

---

## 1. Overview

Add a `ProjectTeamListView` page at `/project/<pk>/teams/` that lists all teams belonging to a project. Teams are shown in a table with their name, description, affiliated models (linked), and member count. The project is shown as context in the page heading and breadcrumb — not as a table column.

---

## 2. Domain Model Change

### New edge label: `_contains`

Introduce `_contains` as a generic, infrastructure-level `EntityRelationship` label for direct project ownership of any entity kind. The `_` prefix is the established convention distinguishing system/infrastructure edges from semantic domain edges (`runs`, `requires`, `affiliated`).

```
project →[_contains]→ team
project →[_contains]→ dataset   (future)
project →[_contains]→ task      (future)
```

This label follows the `CONTAINS` convention in Neo4j/Gremlin — the canonical generic ownership label in graph databases.

**No migration required** — `EntityRelationship.label` already supports arbitrary strings. No new model fields are added.

### Config submit change

`ConfigSubmitAPI` must write a `_contains` edge from the project entity to each team entity it creates, in addition to the existing `affiliated` edge (team → model). This ensures teams created via config are discoverable via `downstream(project)`.

### ADR update

Document `_contains` as the generic ownership edge label convention in ADR 0004 (domain entity graph).

---

## 3. URL & View

| Item | Value |
|------|-------|
| URL pattern | `project/<int:pk>/teams/` |
| URL name | `project_team_list` |
| View class | `ProjectTeamListView` |
| File | `pipes/family/views/project/ProjectTeamListView.py` |
| Template | `pipes/family/templates/project/project-team-list.html` |
| RBAC | `min_level=1` (Viewer) — same as `ProjectOverviewView` |

Register in `pipes/family/urls.py` alongside existing project routes.
Export from `pipes/family/views/project/__init__.py`.

---

## 4. Data Query

Two queries — no N+1:

```python
# 1. All team entities under the project (PostgreSQL recursive CTE)
team_entities = downstream(project).filter(kind='team').prefetch_related(
    Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
)

# 2. Affiliated models for all teams — one bulk query
affiliated_rels = EntityRelationship.objects.filter(
    source__in=team_entities,
    label='affiliated',
).select_related('target').prefetch_related(
    Prefetch('target__versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
)
```

Build a `{team_pk: [model_entity, ...]}` map in Python before passing to the template.

---

## 5. Template

**File:** `pipes/family/templates/project/project-team-list.html`

**Breadcrumb:**
```
MyProject › Projects › Project(<project name>) › Teams
```

**Page structure:**
- Heading: "Teams" with project name as subtitle context (e.g. `Teams for Project(Hydrogen Analysis)`)
- Table: `class="table k-table"`
- Empty state: `<p class="text-muted small">No teams yet.</p>`

**Table columns:**

| Column | Source | Notes |
|--------|--------|-------|
| Team Name | `metadata['name']` | Plain text |
| Description | `metadata['description']` | Truncated, `text-muted` |
| Affiliated Models | `affiliated_models[team.pk]` | Comma-separated `<a href="#">` links (placeholder); "—" if none |
| # Members | `len(metadata['members'])` | Integer count |

**Left sidebar:** `{% include "project-left-sidebar.html" %}` — already has the Teams nav item. Fix the `href="#"` for the Teams link to `{% url 'project_team_list' entity.pk %}`.

---

## 6. Sidebar Fix

In `pipes/family/templates/project/project-left-sidebar.html`, update the Teams `<a>` from:
```html
<a href="#" ...>
```
to:
```html
<a href="{% url 'project_team_list' entity.pk %}" ...>
```

---

## 7. Out of Scope

- Team creation UI (future)
- Model detail page (model links are `href="#"` placeholders)
- Dataset, task list pages (use `_contains` pattern when built)
- Pagination (teams per project expected to be small)
