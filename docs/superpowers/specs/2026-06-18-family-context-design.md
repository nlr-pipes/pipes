# Spec: Family Context — Session-Backed Active Family & Subnav Selector

**Date:** 2026-06-18
**ADR:** 0011 — `docs/ADRs/0011-family-context.md`
**Branch:** update-config

---

## Goal

Give users a global, session-persisted "active family" selector visible in the subnav bar on all authenticated pages. Family controls schemas, validators, and UI element display — it must be consciously chosen and clearly visible at all times.

---

## Architecture Overview

```
User clicks family in dropdown
        │
        ▼
POST /set-family/  (SetFamilyView)
  → validate family exists in DB
  → request.session['active_family'] = name
  → redirect to HTTP_REFERER
        │
        ▼
Every subsequent request:
  active_family_context (context processor)
  → reads session['active_family'] (default: 'default')
  → injects active_family (Family obj) + all_families (queryset)
  → available in all templates
        │
        ▼
base.html subnav bar (right side)
  → renders compact pill-badge dropdown
  → submits form on click → loops back to SetFamilyView
```

---

## Components

### 1. Context Processor — `pipes/family/context_processors.py`

New file. Single function `active_family_context(request)`:

- Skip for unauthenticated requests (return `{}`)
- Read `name = request.session.get('active_family', 'default')`
- Try `Family.objects.get(name=name)`, fall back to `Family.objects.get(name='default')` on `DoesNotExist`
- Return `{'active_family': family_obj, 'all_families': Family.objects.all().order_by('display_name')}`

Register in `pipes/settings/base.py` under `TEMPLATES[0]['OPTIONS']['context_processors']`.

---

### 2. SetFamilyView — `pipes/family/views/SetFamilyView.py`

New file. `LoginRequired` POST-only view:

```
class SetFamilyView(LoginRequiredMixin, View):
    def post(self, request):
        name = request.POST.get('family', '').strip()
        if Family.objects.filter(name=name).exists():
            request.session['active_family'] = name
        redirect_to = request.META.get('HTTP_REFERER', '/')
        return redirect(redirect_to)
```

- Silently ignores invalid family names (no error state needed — bad values can only come from tampering)
- Exported from `pipes/family/views/__init__.py`

---

### 3. URL Registration — `pipes/urls.py`

Add to the root URL conf (not the family app URLs, since it's a global endpoint):

```python
path('set-family/', SetFamilyView.as_view(), name='set_family'),
```

---

### 4. ProjectListView — `pipes/family/views/project/ProjectListView.py`

Change `family = self.kwargs['family']` → `family = self.request.session.get('active_family', 'default')`.

Remove the `kwargs={'family': 'default'}` from the URL pattern in `pipes/family/urls.py`. The `project_list` URL pattern becomes simply:

```python
path("myproject/projects/", ProjectListView.as_view(), name="project_list"),
```

---

### 5. Subnav Widget — `base.html`

Inside the subnav `<nav class="... border-top border-bottom" ...>` → `<div class="container-fluid">`, append after the `{% block sub_nav %}` block:

```html
{% if request.user.is_authenticated %}
<div class="ms-auto d-flex align-items-center">
  <div class="dropdown" x-data>
    <button class="btn btn-sm d-flex align-items-center gap-2 rounded-pill border px-3 py-1"
            style="font-size:0.8rem; background:#f8f9fa;"
            data-bs-toggle="dropdown" aria-expanded="false">
      <i class="fa-solid fa-layer-group" style="color:#0079C2;"></i>
      <span class="fw-semibold">{{ active_family.display_name }}</span>
      <span class="text-muted" style="font-size:0.72rem;">v{{ active_family.version }}</span>
      <i class="fa-solid fa-chevron-down" style="font-size:0.65rem;"></i>
    </button>
    <ul class="dropdown-menu dropdown-menu-end shadow-sm" style="min-width:200px;">
      <li><span class="dropdown-header text-muted" style="font-size:0.72rem;letter-spacing:.05em;">FAMILY</span></li>
      <li><hr class="dropdown-divider my-1"></li>
      {% for fam in all_families %}
      <li>
        {% if fam.name == active_family.name %}
        <span class="dropdown-item d-flex justify-content-between align-items-center fw-semibold" style="cursor:default;">
          <span>
            <i class="fa-solid fa-check me-2" style="color:#0079C2;font-size:0.75rem;"></i>{{ fam.display_name }}
          </span>
          <small class="text-muted">v{{ fam.version }}</small>
        </span>
        {% else %}
        <form method="post" action="{% url 'set_family' %}">
          {% csrf_token %}
          <input type="hidden" name="family" value="{{ fam.name }}">
          <button type="submit" class="dropdown-item d-flex justify-content-between align-items-center">
            <span>
              <i class="fa-solid fa-check me-2 invisible" style="font-size:0.75rem;"></i>{{ fam.display_name }}
            </span>
            <small class="text-muted">v{{ fam.version }}</small>
          </button>
        </form>
        {% endif %}
      </li>
      {% endfor %}
    </ul>
  </div>
</div>
{% endif %}
```

Key details:
- Active family item is a non-clickable `<span>` with a visible checkmark
- Inactive family items are `<button type="submit">` inside their own `<form>` — no JS needed beyond Bootstrap dropdown
- `dropdown-menu-end` aligns the dropdown to the right edge
- Pill button uses `#f8f9fa` background with a border — neutral, not competing with the blue primary nav
- The `invisible` checkmark on inactive items preserves left-alignment of names

---

## Files Changed

| File | Action |
|---|---|
| `pipes/family/context_processors.py` | Create |
| `pipes/family/views/SetFamilyView.py` | Create |
| `pipes/family/views/__init__.py` | Export `SetFamilyView` |
| `pipes/settings/base.py` | Register context processor |
| `pipes/urls.py` | Add `set-family/` URL |
| `pipes/family/urls.py` | Remove `kwargs={'family': 'default'}` from `project_list` |
| `pipes/family/views/project/ProjectListView.py` | Read family from session |
| `pipes/home/templates/base.html` | Add selector widget to subnav |

---

## Out of Scope

- Per-user DB persistence of active family (deferred — session is sufficient for now)
- Applying family filter to Catalog, Config, or Diagram views (those don't currently filter by family)
- Family-specific UI label overrides in templates (e.g. "Use Cases" instead of "Projects" for `ifac`) — separate feature
