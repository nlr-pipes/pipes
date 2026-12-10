# ADR 0011 — Family Context: Session-Backed Active Family & Subnav Selector

**Status:** Accepted
**Date:** 2026-06-18
**Updated:** 2026-06-18, 2026-06-24, 2026-11-06, 2026-11-24

---

## Context

`Family` is a first-class concept in PIPES that controls schemas, validators, and UI element display. Each `Entity` belongs to a family (e.g. `default`, `gsc`), and views like `ProjectListView` use the family to filter entities, resolve kind labels, and dispatch validators.

Before this ADR, the active family was hardcoded as a URL kwarg (`kwargs={'family': 'default'}`) in `pipes/family/urls.py`. Users had no way to switch family context, and all project work was silently scoped to `default`. As PIPES grows to support multiple contrib families, users need to select and maintain an active family as a global PIPES state.

---

## Decision

### 1. Session-backed active family

The active family is stored in `request.session['active_family']` as the family `name` string (e.g. `'default'`). It defaults to `'default'` when unset.

A dedicated endpoint `POST /set-family/` (view: `SetFamilyView`) accepts a `family` POST parameter, validates that the named `Family` exists in the database, saves it to the session, then redirects back to the referring page via `HTTP_REFERER` (falling back to `/`). This triggers a full page reload so the new family context takes effect immediately on the current page.

### 1a. Section default family

Each section landing page sets the active family when it is opened (`pipes/family/helpers/section_family.py:apply_section_family`):

| Page | View | Family set on open |
|---|---|---|
| `/catalog-space/` | `MyCatalogView` | `gsc` (`CATALOG_DEFAULT_FAMILY`) |
| `/project-space/` | `MyProjectView` | `default` (`PROJECT_DEFAULT_FAMILY`) |

The default is applied on every GET of the landing page, before the view reads the session, so the page and its labels render in that family. Other pages in a section keep whatever family is active. The family selector still works on a landing page: `SetFamilyView` stores the path it redirects to in `session['family_switched_to']` (`mark_family_switched`), and the landing page skips its default when that stored path is its own, consuming the value. Opening the landing page again applies the default. Anonymous visitors are skipped, and a family that isn't registered leaves the session unchanged.

### 2. Context processor

`pipes/family/context_processors.py` defines `active_family_context(request)`. On every authenticated request it:

- Reads `request.session.get('active_family', 'default')`
- Resolves the active `Family` via a safe three-level fallback: session name → `default` → any family → returns `{}` if no families exist
- Queries `Family.objects.all().order_by('display_name')` for the dropdown list
- Builds `kind_labels` — a dict mapping each `FamilyKind.kind` to its `label_plural` (e.g. `{'project': 'Projects', 'model': 'Models', ...}` for `default`; `{'project': 'Use Cases', 'model': 'Tools', ...}` for `gsc`)
- Builds `kind_labels_singular` — a dict mapping each `FamilyKind.kind` to its `label` (singular form, e.g. `{'project': 'Project', 'model': 'Model', ...}`)
- Injects `active_family` (a `Family` instance), `all_families` (queryset), `kind_labels` (dict), and `kind_labels_singular` (dict) into the template context

The context processor is registered in `TEMPLATES[0]['OPTIONS']['context_processors']` in `pipes/settings/base.py`.

### 3. Views read from session

The following views all read `self.request.session.get('active_family', 'default')` to scope their queries to the active family:

| View | Location | Filter applied to |
|---|---|---|
| `ProjectListView` | `pipes/project/views/` | `Entity` (family + kind='project') |
| `ProjectMilestoneListView` | `pipes/project/views/` | `Entity` (family + kind='project') |
| `MyProjectView` | `pipes/project/views/` | `Entity` (family + kind='project') |
| `ConfigRecordListView` | `pipes/config/views/` | `ConfigRecord.family` (MyProject section only) |
| `DiagramRecordListView` | `pipes/diagram/views/` | `DiagramRecord.family` |
| `AccessRoleListView` | `pipes/access/views/` | `Entity` (family + kind='project') |

The `project_list` URL pattern carries no `family` kwarg; family is read from the session.

### 4. Subnav selector widget

The family selector is rendered in `base.html` inside the subnav `<nav>` bar, on the right side (`ms-auto`), visible on all authenticated pages.

**Visual design:** Borderless, transparent button showing the active family's `display_name`, its `version` in muted text, and a caret. Expands to a Bootstrap dropdown on click.

**Dropdown contents:**
- Header: "FAMILY OPTIONS" (uppercase muted label, not clickable)
- Divider
- One item per family in `all_families`: shows `display_name` + `version`. The active family is a non-clickable `<span>` with a blue `✓` checkmark and bold styling. Inactive families are `<button type="submit">` elements inside individual `<form>` tags with an invisible checkmark for alignment.

**Interaction:** Each inactive family item submits a `<form method="POST" action="{% url 'set_family' %}">` with a hidden `family` input. No JS bundle required — Bootstrap dropdown handles open/close.

**Single family:** The selector is always shown, even when only one family exists — it serves as a PIPES context indicator.

---

## URL

```
POST /set-family/    name: set_family    view: SetFamilyView
```

Registered in `pipes/family/urls.py`.

---

## Template context variables

| Variable | Type | Description |
|---|---|---|
| `active_family` | `Family` instance | The currently active family for this session |
| `all_families` | QuerySet | All `Family` rows ordered by `display_name` |
| `kind_labels` | dict | Maps `FamilyKind.kind` → `label_plural` for the active family (e.g. `{'project': 'Projects', 'model': 'Models', ...}`) |
| `kind_labels_singular` | dict | Maps `FamilyKind.kind` → `label` (singular) for the active family (e.g. `{'project': 'Project', 'model': 'Model', ...}`) |

---

## Consequences

- All authenticated pages automatically show the family selector without per-template changes.
- Six views scope their queries to the active family: `ProjectListView`, `ProjectMilestoneListView`, `MyProjectView`, `ConfigRecordListView` (MyProject only), `DiagramRecordListView`, and `AccessRoleListView`.
- UI labels (breadcrumbs, page headings, sidebar nav items, empty-state messages) use `kind_labels` and `kind_labels_singular` throughout: project listing, all project sub-pages (overview, runs, run detail, pipeline, timeline, teams, team detail, models, model detail, access groups, access roles), MyProject dashboard, catalog sidebar, and the global access roles page — switching family updates all labels without individual template changes.
- The active family persists for the duration of the browser session (Django's default session backend).
- Adding a new contrib family (via `sync_families`) makes it immediately available in the selector without code changes.
- Family is not per-device persistent — it resets to `default` on new sessions. Per-user DB persistence is deferred.
- Opening My Catalog always switches to GSC and opening My Project always switches to Default, so a family chosen in one section does not carry over when the user enters the other section through its landing page.
