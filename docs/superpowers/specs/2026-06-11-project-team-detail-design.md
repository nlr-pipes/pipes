# Project Team Detail Page — Design Spec

**Date:** 2026-06-11
**Status:** Approved

---

## 1. Overview

Add a `ProjectTeamDetailView` page at `/project/<project_pk>/teams/<team_pk>/` that shows full detail for a single team within a project context. Team name in the teams list table is linked to this page.

---

## 2. URL & View

| Item | Value |
|------|-------|
| URL pattern | `project/<int:project_pk>/teams/<int:team_pk>/` |
| URL name | `project_team_detail` |
| View class | `ProjectTeamDetailView` |
| File | `pipes/family/views/project/ProjectTeamDetailView.py` |
| Template | `pipes/family/templates/project/project-team-detail.html` |
| RBAC | `min_level=1` (Viewer) on the project entity |

**Security:** Verify the team is a downstream descendant of the project (via `downstream(project)`) before rendering. If the team PK is not downstream of the given project PK, return 404. This prevents accessing another project's team by guessing PKs.

---

## 3. Data Query

Two queries — no N+1:

```python
project = get_object_or_404(Entity, pk=project_pk)
# RBAC check on project

team = get_object_or_404(
    downstream(project).filter(kind='team'),
    pk=team_pk,
)
# raises 404 if team not under this project

meta = team.current_version.metadata  # name, description, members

# Affiliated models — one query
affiliated_models = Entity.objects.filter(
    incoming_relationships__source=team,
    incoming_relationships__label='affiliated',
)
```

---

## 4. Template

**File:** `pipes/family/templates/project/project-team-detail.html`

**Breadcrumb:**
```
MyProject › Projects › Project(<project name>) › Teams › Team(<team name>)
```

**Page structure:**
- `{% block title %}Team(<team name>) — PIPES{% endblock %}`
- Heading: team name (`metadata['name']`)
- Subtitle: team description (`metadata['description']`) — omit if empty
- Left sidebar: `{% include "project/project-left-sidebar.html" %}` — Teams link remains active (`project_team_list` url_name on sidebar; detail page does not have its own url_name in the sidebar)

**Members card/table:**

Columns: First Name | Last Name | Email | Organization

Each row from `metadata['members']` (list of Person dicts). Empty state: "No members listed."

**Affiliated Models section:**

Simple list of model name links (`href="#"` placeholder). Empty state: "No affiliated models."

---

## 5. Team List Link Fix

In `pipes/family/templates/project/project-team-list.html`, replace the plain `{{ team.name }}` text in the Name column with:

```html
<a href="{% url 'project_team_detail' entity.pk team.entity.pk %}">{{ team.name }}</a>
```

---

## 6. Out of Scope

- Model detail page (model links stay `href="#"`)
- Editing team members
- Pagination of members (teams expected to be small)
