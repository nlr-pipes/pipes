# Family Context Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a session-backed active family selector to the subnav bar so users can switch their global PIPES workspace family from any authenticated page.

**Architecture:** A context processor reads `request.session['active_family']` and injects `active_family` + `all_families` into every template. A `SetFamilyView` endpoint handles POST to update the session and reload. `base.html` renders a compact pill-badge dropdown on the subnav right side. `ProjectListView` reads family from session instead of URL kwargs.

**Tech Stack:** Django sessions, Django context processors, Bootstrap 5 dropdown, Alpine.js (already vendored), Django class-based views.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- No new JS bundles — use Alpine.js and Bootstrap already loaded in `base.html`
- Family `name` field is the session key value (e.g. `'default'`, `'ifac'`)
- `kind` for `ProjectListView` is always `'project'` — only `family` moves to session
- Do not use `.venv` or pyenv — tests run in Docker

---

### Task 1: Context Processor

**Files:**
- Create: `pipes/family/context_processors.py`
- Modify: `pipes/settings/base.py` (register processor)
- Test: `pipes/family/tests/test_context_processor.py`

**Interfaces:**
- Produces: `active_family_context(request)` → dict with `active_family: Family` and `all_families: QuerySet`
- Consumes: `pipes.family.models.Family`

- [ ] **Step 1: Write the failing test**

Create `pipes/family/tests/test_context_processor.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory

from pipes.family.context_processors import active_family_context
from pipes.family.models import Family


class ActiveFamilyContextProcessorTest(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='u1', password='pass')
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default', 'version': '1.0.0'})
        Family.objects.get_or_create(name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0'})

    def _make_request(self, session_family=None):
        request = self.factory.get('/')
        request.user = self.user
        request.session = {}
        if session_family:
            request.session['active_family'] = session_family
        return request

    def test_returns_default_family_when_session_unset(self):
        request = self._make_request()
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'default')

    def test_returns_selected_family_from_session(self):
        request = self._make_request(session_family='ifac')
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'ifac')

    def test_falls_back_to_default_on_stale_session_value(self):
        request = self._make_request(session_family='nonexistent')
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'default')

    def test_all_families_returned(self):
        request = self._make_request()
        ctx = active_family_context(request)
        names = list(ctx['all_families'].values_list('name', flat=True))
        self.assertIn('default', names)
        self.assertIn('ifac', names)

    def test_returns_empty_for_unauthenticated(self):
        from django.contrib.auth.models import AnonymousUser
        request = self._make_request()
        request.user = AnonymousUser()
        ctx = active_family_context(request)
        self.assertEqual(ctx, {})
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_context_processor --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'active_family_context'`

- [ ] **Step 3: Create the context processor**

Create `pipes/family/context_processors.py`:

```python
from pipes.family.models import Family


def active_family_context(request):
    if not request.user.is_authenticated:
        return {}
    name = request.session.get('active_family', 'default')
    try:
        family = Family.objects.get(name=name)
    except Family.DoesNotExist:
        family = Family.objects.get(name='default')
    return {
        'active_family': family,
        'all_families': Family.objects.all().order_by('display_name'),
    }
```

- [ ] **Step 4: Register in settings**

In `pipes/settings/base.py`, add to `TEMPLATES[0]['OPTIONS']['context_processors']`:

```python
"context_processors": [
    "django.template.context_processors.debug",
    "django.template.context_processors.request",
    "django.contrib.auth.context_processors.auth",
    "django.contrib.messages.context_processors.messages",
    "pipes.family.context_processors.active_family_context",  # add this line
],
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_context_processor --settings pipes.settings.local
```

Expected: 5 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/family/context_processors.py pipes/family/tests/test_context_processor.py pipes/settings/base.py
git commit -m "feat: add active_family context processor with session-backed family selection"
```

---

### Task 2: SetFamilyView

**Files:**
- Create: `pipes/family/views/SetFamilyView.py`
- Modify: `pipes/family/views/__init__.py` (export)
- Modify: `pipes/urls.py` (register URL)
- Test: `pipes/family/tests/test_set_family_view.py`

**Interfaces:**
- Consumes: `pipes.family.models.Family`
- Produces: `SetFamilyView` exported from `pipes.family.views`; URL name `set_family` at `POST /set-family/`

- [ ] **Step 1: Write the failing test**

Create `pipes/family/tests/test_set_family_view.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.family.models import Family


class SetFamilyViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default', 'version': '1.0.0'})
        Family.objects.get_or_create(name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0'})
        self.url = reverse('set_family')

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.post(self.url, {'family': 'ifac'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_sets_valid_family_in_session(self):
        self.client.login(username='u1', password='pass')
        self.client.post(self.url, {'family': 'ifac'}, HTTP_REFERER='/myproject/')
        self.assertEqual(self.client.session['active_family'], 'ifac')

    def test_redirects_to_referer(self):
        self.client.login(username='u1', password='pass')
        response = self.client.post(self.url, {'family': 'ifac'}, HTTP_REFERER='/myproject/projects/')
        self.assertRedirects(response, '/myproject/projects/', fetch_redirect_response=False)

    def test_redirects_to_root_when_no_referer(self):
        self.client.login(username='u1', password='pass')
        response = self.client.post(self.url, {'family': 'ifac'})
        self.assertRedirects(response, '/', fetch_redirect_response=False)

    def test_ignores_invalid_family_name(self):
        self.client.login(username='u1', password='pass')
        self.client.post(self.url, {'family': 'nonexistent'}, HTTP_REFERER='/myproject/')
        self.assertNotIn('active_family', self.client.session)

    def test_get_not_allowed(self):
        self.client.login(username='u1', password='pass')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_set_family_view --settings pipes.settings.local
```

Expected: `NoReverseMatch: Reverse for 'set_family' not found`

- [ ] **Step 3: Create SetFamilyView**

Create `pipes/family/views/SetFamilyView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.views import View

from pipes.family.models import Family


class SetFamilyView(LoginRequiredMixin, View):
    http_method_names = ['post']

    def post(self, request):
        name = request.POST.get('family', '').strip()
        if Family.objects.filter(name=name).exists():
            request.session['active_family'] = name
        redirect_to = request.META.get('HTTP_REFERER', '/')
        return redirect(redirect_to)
```

- [ ] **Step 4: Export from views __init__**

In `pipes/family/views/__init__.py`, add `SetFamilyView` to the existing imports:

```python
from .project import (
    ProjectAccessGroupListView,
    ProjectAccessRoleListView,
    ProjectDeleteView,
    ProjectListView,
    ProjectMilestoneListView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectRunDetailView,
    ProjectRunListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
    ProjectTimelineView,
)
from .SetFamilyView import SetFamilyView
```

- [ ] **Step 5: Register URL in pipes/urls.py**

In `pipes/urls.py`, add the import and URL. Add after the existing imports at the top:

```python
from pipes.family.views import SetFamilyView
```

Add to `urlpatterns` (before the wagtail catch-all at the bottom):

```python
path("set-family/", SetFamilyView.as_view(), name="set_family"),
```

The urlpatterns block should look like:

```python
urlpatterns = [
    # Built-in paths
    path("wagtailadmin/", include(wagtailadmin_urls)),
    path("djangoadmin/", admin.site.urls),
    path("documents/", include(wagtaildocs_urls)),
    # Custom paths
    path("", include("pipes.home.urls")),
    path("", include("pipes.project.urls")),
    path("", include("pipes.access.urls")),
    path("", include("pipes.accounts.urls")),
    path("", include("pipes.catalog.urls")),
    path("", include("pipes.domain.urls")),
    path("", include("pipes.config.urls")),
    path("", include("pipes.diagram.urls")),
    path("", include("pipes.family.urls")),
    path("set-family/", SetFamilyView.as_view(), name="set_family"),
] + apipatterns
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_set_family_view --settings pipes.settings.local
```

Expected: 6 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/family/views/SetFamilyView.py pipes/family/views/__init__.py pipes/family/tests/test_set_family_view.py pipes/urls.py
git commit -m "feat: add SetFamilyView to persist active family in session"
```

---

### Task 3: ProjectListView reads family from session

**Files:**
- Modify: `pipes/family/views/project/ProjectListView.py`
- Modify: `pipes/family/urls.py` (remove family/kind kwargs)
- Modify: `pipes/family/tests/test_project_list_view.py` (update setUp to set session)

**Interfaces:**
- Consumes: `request.session['active_family']` (set by `SetFamilyView`)

- [ ] **Step 1: Read the full existing test file**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_list_view --settings pipes.settings.local
```

Verify all existing tests pass before making changes. Note the count.

- [ ] **Step 2: Update ProjectListView**

In `pipes/family/views/project/ProjectListView.py`, replace both occurrences of `self.kwargs['family']` and `self.kwargs['kind']` with session/hardcoded values:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity


class ProjectListView(LoginRequiredMixin, ListView):
    model = Entity
    template_name = 'project/project-list.html'
    context_object_name = 'entities'
    paginate_by = 50

    def get_queryset(self):
        family = self.request.session.get('active_family', 'default')
        kind = 'project'
        qs = self._accessible_entities(self.request.user, family, kind)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(versions__metadata__name__icontains=q)
                | Q(versions__metadata__title__icontains=q)
                | Q(versions__metadata__owner__first_name__icontains=q)
                | Q(versions__metadata__owner__last_name__icontains=q)
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['family'] = self.request.session.get('active_family', 'default')
        ctx['kind'] = 'project'
        ctx['q'] = self.request.GET.get('q', '')

        entities = ctx['entities']
        ct = ContentType.objects.get_for_model(Entity)
        entity_pks = [e.pk for e in entities]

        bindings = GroupResourceBinding.objects.filter(
            content_type=ct,
            object_id__in=entity_pks,
        ).select_related('group')

        groups_by_entity = {}
        for b in bindings:
            groups_by_entity.setdefault(b.object_id, []).append(b.group)

        for entity in entities:
            entity.access_groups = groups_by_entity.get(entity.pk, [])

        config_qs = ConfigRecord.objects.filter(
            entities__pk__in=entity_pks,
        ).order_by('-created_at')
        config_by_entity = {}
        for cfg in config_qs:
            for eid in cfg.entities.filter(pk__in=entity_pks).values_list('pk', flat=True):
                if eid not in config_by_entity:
                    config_by_entity[eid] = cfg

        for entity in entities:
            entity.latest_config = config_by_entity.get(entity.pk)

        return ctx

    def _accessible_entities(self, user, family, kind):
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind=kind)

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family=family, kind=kind,
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
```

- [ ] **Step 3: Update URL pattern in pipes/family/urls.py**

Remove `kwargs={'family': 'default', 'kind': 'project'}` from the project_list path:

```python
path("myproject/projects/",
     ProjectListView.as_view(), name="project_list"),
```

- [ ] **Step 4: Run existing project list tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_list_view --settings pipes.settings.local
```

The tests use `reverse('project_list')` and create `'default'` family entities. They should still pass because the view defaults to `'default'` when session is unset. If any test sets `kwargs` on the URL, update it to instead set the session: `session = self.client.session; session['active_family'] = 'default'; session.save()`.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/views/project/ProjectListView.py pipes/family/urls.py
git commit -m "feat: ProjectListView reads active family from session instead of URL kwargs"
```

---

### Task 4: Subnav family selector widget in base.html

**Files:**
- Modify: `pipes/home/templates/base.html`

**Interfaces:**
- Consumes: `active_family` (Family instance), `all_families` (QuerySet) — injected by context processor from Task 1
- Consumes: URL name `set_family` — registered in Task 2

- [ ] **Step 1: Locate the subnav block in base.html**

The subnav is at lines 73–78:

```html
<!-- Sub Navigation -->
<nav class="navbar navbar-expand-lg navbar-light bg-white py-1 border-top border-bottom" style="height: 45px;">
  <div class="container-fluid">
    {% block sub_nav %}{% endblock sub_nav %}
  </div>
</nav>
```

- [ ] **Step 2: Add the family selector**

Replace the subnav block with:

```html
      <!-- Sub Navigation -->
      <nav class="navbar navbar-expand-lg navbar-light bg-white py-1 border-top border-bottom" style="height: 45px;">
        <div class="container-fluid">
          {% block sub_nav %}{% endblock sub_nav %}
          {% if request.user.is_authenticated %}
          <div class="ms-auto d-flex align-items-center">
            <div class="dropdown">
              <button class="btn btn-sm d-flex align-items-center gap-2 rounded-pill border px-3 py-1"
                      style="font-size:0.8rem; background:#f8f9fa;"
                      data-bs-toggle="dropdown" aria-expanded="false">
                <i class="fa-solid fa-layer-group" style="color:#0079C2;"></i>
                <span class="fw-semibold">{{ active_family.display_name }}</span>
                <span class="text-muted" style="font-size:0.72rem;">v{{ active_family.version }}</span>
                <i class="fa-solid fa-chevron-down" style="font-size:0.65rem;"></i>
              </button>
              <ul class="dropdown-menu dropdown-menu-end shadow-sm" style="min-width:210px;">
                <li><span class="dropdown-header" style="font-size:0.7rem;letter-spacing:.06em;text-transform:uppercase;">Family</span></li>
                <li><hr class="dropdown-divider my-1"></li>
                {% for fam in all_families %}
                <li>
                  {% if fam.name == active_family.name %}
                  <span class="dropdown-item d-flex justify-content-between align-items-center fw-semibold" style="cursor:default;">
                    <span>
                      <i class="fa-solid fa-check me-2" style="color:#0079C2;font-size:0.75rem;"></i>{{ fam.display_name }}
                    </span>
                    <small class="text-muted ms-3">v{{ fam.version }}</small>
                  </span>
                  {% else %}
                  <form method="post" action="{% url 'set_family' %}">
                    {% csrf_token %}
                    <input type="hidden" name="family" value="{{ fam.name }}">
                    <button type="submit" class="dropdown-item d-flex justify-content-between align-items-center">
                      <span>
                        <i class="fa-solid fa-check me-2" style="visibility:hidden;font-size:0.75rem;"></i>{{ fam.display_name }}
                      </span>
                      <small class="text-muted ms-3">v{{ fam.version }}</small>
                    </button>
                  </form>
                  {% endif %}
                </li>
                {% endfor %}
              </ul>
            </div>
          </div>
          {% endif %}
        </div>
      </nav>
```

- [ ] **Step 3: Run all family tests**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 4: Run full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass (no regressions in config, diagram, access, accounts).

- [ ] **Step 5: Commit**

```bash
git add pipes/home/templates/base.html
git commit -m "feat: add family selector pill-badge dropdown to subnav bar"
```

---

## Self-Review

**Spec coverage:**
- ✅ Session-backed active family (`request.session['active_family']`) — Task 1 + 2
- ✅ `SetFamilyView` at `POST /set-family/` — Task 2
- ✅ Context processor injects `active_family` + `all_families` — Task 1
- ✅ Registered in `base.py` context processors — Task 1
- ✅ `ProjectListView` reads family from session — Task 3
- ✅ URL kwargs removed — Task 3
- ✅ Compact pill-badge dropdown in subnav right — Task 4
- ✅ Always shown (single family case handled — loop still renders one item) — Task 4
- ✅ Active family gets checkmark + bold; inactive items submit form — Task 4
- ✅ Unauthenticated: context processor returns `{}`, widget hidden by `{% if request.user.is_authenticated %}` — Tasks 1 + 4
- ✅ Fallback to `default` on stale session — Task 1

**Placeholder scan:** No TBDs, no "similar to" references, all code blocks are complete.

**Type consistency:** `active_family` is a `Family` instance throughout; `all_families` is a QuerySet throughout; `SetFamilyView` name matches in `__init__.py`, `urls.py`, and tests.
