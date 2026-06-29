# Docs System (ADR 0013) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the PIPES docs system: schema auto-discovery from Pydantic models, inline superuser management of left sidebar FullDoc links, and right sidebar SideDoc attachment to any Django view.

**Architecture:** At startup, `DocsConfig.ready()` scans `pipes/family/contrib/*/schemas/*.py` and builds an in-memory `SCHEMA_REGISTRY` grouped by family. A new `ViewSideDocBinding` model maps Django URL names to `SideDoc` pages; a context processor injects the bound page into every template. Superusers manage both the left sidebar menu items and right sidebar bindings via HTMX endpoints inside the UI itself.

**Tech Stack:** Django 4+, Wagtail CMS, Pydantic v2, HTMX, Alpine.js, Bootstrap 5, SortableJS (to be vendored).

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local`
- All inline management endpoints require `request.user.is_superuser`; return HTTP 403 otherwise
- `view_name` in `ViewSideDocBinding` stores the Django URL name (e.g. `"project_overview"`), not the Python class name
- HTMX endpoints return HTML partials, not JSON
- Schema auto-discovery filters classes by `cls.__module__` to exclude re-exported imports
- `DocsMenu` Wagtail `@register_snippet` is removed — models managed only through inline UI
- Old `docs/registry.py` and `SCHEMA_REGISTRY` import are deleted in Task 1

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `pipes/docs/apps.py` | Modify | `ready()` triggers schema auto-discovery |
| `pipes/docs/schema_registry.py` | Create | `build_schema_registry()` + module-level `SCHEMA_REGISTRY` |
| `pipes/docs/registry.py` | Delete | Old hardcoded registry — superseded |
| `pipes/docs/models.py` | Modify | Remove `SCHEMA_REGISTRY` import + `@register_snippet`; add `ViewSideDocBinding`; fix `SchemaDoc` routes |
| `pipes/docs/utils.py` | Modify | Add `_is_orphaned(binding)` helper |
| `pipes/docs/context_processors.py` | Create | `side_doc_context` — injects `side_doc_page`, `side_doc_view_name`, `side_doc_binding_orphaned` |
| `pipes/docs/urls.py` | Create | Wire all 7 sidebar management endpoints under `docs/sidebar/` |
| `pipes/docs/views/__init__.py` | Create | Empty |
| `pipes/docs/views/left_sidebar.py` | Create | `LeftPagesView`, `LeftItemCreateView`, `LeftItemReorderView`, `LeftItemDeleteView` |
| `pipes/docs/views/right_sidebar.py` | Create | `RightPagesView`, `RightBindingUpsertView`, `RightBindingDeleteView` |
| `pipes/docs/templates/docs-left-sidebar.html` | Rewrite | FullDoc links (superuser controls) + auto-discovered schema section |
| `pipes/docs/templates/schema-doc-index-page.html` | Modify | Use `SCHEMA_REGISTRY` from `schema_registry` module |
| `pipes/docs/templates/partials/left-sidebar-items.html` | Create | HTMX re-render target for left sidebar item list |
| `pipes/docs/templates/partials/right-sidebar-content.html` | Create | HTMX re-render target for right sidebar SideDoc + controls |
| `pipes/home/templates/base.html` | Modify | Right sidebar block renders SideDoc content + superuser chooser |
| `pipes/settings/base.py` | Modify | Register `side_doc_context` context processor |
| `pipes/docs/migrations/0002_viewsidedocbinding.py` | Create | Migration for `ViewSideDocBinding` |
| `pipes/docs/tests/__init__.py` | Create | Empty |
| `pipes/docs/tests/test_schema_registry.py` | Create | Tests for auto-discovery |
| `pipes/docs/tests/test_context_processor.py` | Create | Tests for `side_doc_context` |
| `pipes/docs/tests/test_sidebar_views.py` | Create | Tests for all 7 sidebar endpoints |
| `static/vendor/Sortable.min.js` | Create | Vendored SortableJS (download) |

---

## Task 1: Schema Auto-Discovery

**Files:**
- Delete: `pipes/docs/registry.py`
- Create: `pipes/docs/schema_registry.py`
- Modify: `pipes/docs/apps.py`
- Modify: `pipes/docs/models.py` (remove old import + fix `SchemaDoc` routes)
- Create: `pipes/docs/tests/__init__.py`
- Create: `pipes/docs/tests/test_schema_registry.py`

**Interfaces:**
- Produces: `pipes.docs.schema_registry.SCHEMA_REGISTRY` — dict keyed by family name (str), values are lists of `{"name": str, "model": type, "file": str}`
- Produces: `pipes.docs.schema_registry.get_schema_class(family: str, class_name: str) -> type | None`

- [ ] **Step 1: Write failing tests**

Create `pipes/docs/tests/__init__.py` (empty) and `pipes/docs/tests/test_schema_registry.py`:

```python
from django.test import TestCase
from pipes.docs.schema_registry import build_schema_registry, get_schema_class


class SchemaRegistryTest(TestCase):

    def test_build_registry_contains_default_family(self):
        registry = build_schema_registry()
        self.assertIn('default', registry)

    def test_default_family_contains_project_schema(self):
        registry = build_schema_registry()
        names = [entry['name'] for entry in registry['default']]
        self.assertIn('ProjectSchemaV1', names)

    def test_default_family_contains_nested_models(self):
        # Milestone, Assumption, etc. are inner BaseModel subclasses in project.py
        registry = build_schema_registry()
        names = [entry['name'] for entry in registry['default']]
        self.assertIn('Milestone', names)

    def test_entries_have_required_keys(self):
        registry = build_schema_registry()
        for entry in registry['default']:
            self.assertIn('name', entry)
            self.assertIn('model', entry)
            self.assertIn('file', entry)

    def test_get_schema_class_returns_model(self):
        from pipes.family.contrib.default.schemas.project import ProjectSchemaV1
        result = get_schema_class('default', 'ProjectSchemaV1')
        self.assertIs(result, ProjectSchemaV1)

    def test_get_schema_class_returns_none_for_unknown(self):
        result = get_schema_class('default', 'DoesNotExist')
        self.assertIsNone(result)

    def test_get_schema_class_returns_none_for_unknown_family(self):
        result = get_schema_class('nofamily', 'ProjectSchemaV1')
        self.assertIsNone(result)
```

- [ ] **Step 2: Run tests to verify they fail**

```
docker compose exec app python manage.py test pipes.docs.tests.test_schema_registry --settings pipes.settings.local
```
Expected: `ImportError` or `ModuleNotFoundError` — `schema_registry` doesn't exist yet.

- [ ] **Step 3: Create `pipes/docs/schema_registry.py`**

```python
import importlib
import inspect
from pathlib import Path

from pydantic import BaseModel

SCHEMA_REGISTRY: dict = {}


def build_schema_registry() -> dict:
    registry: dict = {}
    contrib_root = Path(__file__).parent.parent / 'family' / 'contrib'

    for schema_file in sorted(contrib_root.glob('*/schemas/*.py')):
        if schema_file.name == '__init__.py':
            continue

        family_name = schema_file.parent.parent.name
        file_stem = schema_file.stem

        # Build dotted module path: pipes.family.contrib.<family>.schemas.<stem>
        module_path = f'pipes.family.contrib.{family_name}.schemas.{file_stem}'
        try:
            module = importlib.import_module(module_path)
        except Exception:
            continue

        for attr_name in dir(module):
            obj = getattr(module, attr_name)
            if (
                inspect.isclass(obj)
                and issubclass(obj, BaseModel)
                and obj is not BaseModel
                and obj.__module__ == module_path
            ):
                registry.setdefault(family_name, []).append({
                    'name': attr_name,
                    'model': obj,
                    'file': file_stem,
                })

    return registry


def get_schema_class(family: str, class_name: str):
    for entry in SCHEMA_REGISTRY.get(family, []):
        if entry['name'] == class_name:
            return entry['model']
    return None
```

- [ ] **Step 4: Update `pipes/docs/apps.py` to populate registry at startup**

```python
from django.apps import AppConfig


class DocsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.docs"

    def ready(self):
        from pipes.docs import schema_registry
        schema_registry.SCHEMA_REGISTRY.update(schema_registry.build_schema_registry())
```

- [ ] **Step 5: Delete `pipes/docs/registry.py`**

```bash
rm pipes/pipes/docs/registry.py
```

- [ ] **Step 6: Update `pipes/docs/models.py` — remove old imports and fix `SchemaDoc` routes**

Remove lines 2-3 (old imports):
```python
# DELETE these two lines:
from .registry import SCHEMA_REGISTRY
from .utils import get_pydantic_model_schema_data
```

Replace with:
```python
from .schema_registry import SCHEMA_REGISTRY, get_schema_class
from .utils import get_pydantic_model_schema_data
```

Replace the entire `SchemaDoc.get_context` and hardcoded route methods with a single dynamic route:

```python
class SchemaDoc(RoutablePageMixin, ContextMixin, Page):
    template = "schema-doc-index-page.html"
    max_count = 1

    content = StreamField([
        ('section', RichTextBlock()),
    ])

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Schema Doc'
        verbose_name_plural = 'Schema Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_schema'

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context['schema_registry'] = SCHEMA_REGISTRY
        return context

    @path('<str:family>/<str:class_name>/')
    def schema_detail(self, request, family, class_name):
        model_class = get_schema_class(family, class_name)
        if model_class is None:
            raise Http404("Schema not found.")
        context = self.get_context(request)
        context['family'] = family
        context['class_name'] = class_name
        context['schema_data'] = get_pydantic_model_schema_data(model_class)
        return render(request, 'schema-doc-detail-page.html', context)
```

Also remove the `@register_snippet` decorator from `DocsMenu`:

```python
# BEFORE:
@register_snippet
class DocsMenu(ClusterableModel):

# AFTER:
class DocsMenu(ClusterableModel):
```

And remove the `register_snippet` import if it's the only usage:
```python
# Remove from imports:
from wagtail.snippets.models import register_snippet
```

- [ ] **Step 7: Run tests to verify they pass**

```
docker compose exec app python manage.py test pipes.docs.tests.test_schema_registry --settings pipes.settings.local
```
Expected: all 7 tests pass.

- [ ] **Step 8: Update `schema-doc-index-page.html` to use the new registry variable**

Replace the contents of `pipes/docs/templates/schema-doc-index-page.html`:

```html
{% extends "base.html" %}

{% block title %}{{ page.title }} | PIPES{% endblock title %}

{% block left_sidebar %}
  {% include "docs-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div class="container-fluid p-4">
    <h1>{{ page.title }}</h1>
    {{ page.content }}
    {% for family, entries in schema_registry.items %}
      <h3 class="mt-4">{{ family|title }}</h3>
      <ul class="list-group mb-3">
        {% for entry in entries %}
          <li class="list-group-item">
            <a href="{{ page.url }}{{ family }}/{{ entry.name }}/">{{ entry.name }}</a>
            <span class="text-muted small ms-2">— {{ entry.file }}.py</span>
          </li>
        {% endfor %}
      </ul>
    {% endfor %}
  </div>
{% endblock content %}
```

- [ ] **Step 9: Commit**

```bash
git add pipes/pipes/docs/apps.py pipes/pipes/docs/schema_registry.py pipes/pipes/docs/models.py
git add pipes/pipes/docs/templates/schema-doc-index-page.html
git add pipes/pipes/docs/tests/__init__.py pipes/pipes/docs/tests/test_schema_registry.py
git rm pipes/pipes/docs/registry.py
git commit -m "feat(docs): auto-discover Pydantic schemas from family contrib dirs"
```

---

## Task 2: `ViewSideDocBinding` Model + Migration

**Files:**
- Modify: `pipes/docs/models.py`
- Modify: `pipes/docs/utils.py`
- Create: `pipes/docs/migrations/0002_viewsidedocbinding.py` (via `makemigrations`)

**Interfaces:**
- Produces: `pipes.docs.models.ViewSideDocBinding` with fields `view_name` (CharField, unique) and `page` (FK → SideDoc, nullable)
- Produces: `pipes.docs.utils._is_orphaned(binding: ViewSideDocBinding | None) -> bool`

- [ ] **Step 1: Add `ViewSideDocBinding` to `pipes/docs/models.py`**

Add after the `SideDoc` class definition:

```python
class ViewSideDocBinding(models.Model):
    view_name = models.CharField(max_length=200, unique=True)
    page = models.ForeignKey(
        "SideDoc",
        on_delete=models.SET_NULL,
        null=True,
        related_name="bindings",
    )

    class Meta:
        db_table = "pipes_docs_view_sidedoc_binding"

    def __str__(self):
        return f"{self.view_name} → {self.page}"
```

- [ ] **Step 2: Add `_is_orphaned` to `pipes/docs/utils.py`**

Append to the existing file:

```python
from django.urls import reverse, NoReverseMatch


def _is_orphaned(binding) -> bool:
    if binding is None:
        return False
    try:
        reverse(binding.view_name)
        return False
    except NoReverseMatch:
        return True
```

- [ ] **Step 3: Generate and apply migration**

```bash
docker compose exec app python manage.py makemigrations docs --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```
Expected: migration file created at `pipes/docs/migrations/0002_viewsidedocbinding.py`, migration applied cleanly.

- [ ] **Step 4: Commit**

```bash
git add pipes/pipes/docs/models.py pipes/pipes/docs/utils.py pipes/pipes/docs/migrations/0002_viewsidedocbinding.py
git commit -m "feat(docs): add ViewSideDocBinding model for view→SideDoc mapping"
```

---

## Task 3: `side_doc_context` Context Processor

**Files:**
- Create: `pipes/docs/context_processors.py`
- Modify: `pipes/settings/base.py`
- Create: `pipes/docs/tests/test_context_processor.py`

**Interfaces:**
- Consumes: `pipes.docs.models.ViewSideDocBinding`, `pipes.docs.utils._is_orphaned`
- Produces: template context keys `side_doc_page` (SideDoc | None), `side_doc_view_name` (str | None), `side_doc_binding_orphaned` (bool), `right_sidebar_hidden` (bool — True only when no content and not superuser, and view is NOT a Wagtail page)

- [ ] **Step 1: Write failing tests**

Create `pipes/docs/tests/test_context_processor.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from unittest.mock import patch, MagicMock

from pipes.docs.context_processors import side_doc_context


class SideDocContextProcessorTest(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='tester', password='pass')
        self.superuser = User.objects.create_superuser(username='admin', password='pass', email='a@b.com')

    def _make_request(self, view_name, user=None):
        request = self.factory.get('/')
        request.user = user or self.user
        match = MagicMock()
        match.view_name = view_name
        request.resolver_match = match
        return request

    def test_returns_empty_dict_when_no_resolver_match(self):
        request = self.factory.get('/')
        request.user = self.user
        request.resolver_match = None
        result = side_doc_context(request)
        self.assertEqual(result, {})

    def test_returns_none_side_doc_when_no_binding(self):
        request = self._make_request('project_overview')
        result = side_doc_context(request)
        self.assertIsNone(result['side_doc_page'])
        self.assertEqual(result['side_doc_view_name'], 'project_overview')
        self.assertFalse(result['side_doc_binding_orphaned'])

    def test_right_sidebar_hidden_for_regular_user_with_no_content(self):
        request = self._make_request('project_overview', user=self.user)
        result = side_doc_context(request)
        self.assertTrue(result['right_sidebar_hidden'])

    def test_right_sidebar_not_hidden_for_superuser_with_no_content(self):
        request = self._make_request('project_overview', user=self.superuser)
        result = side_doc_context(request)
        self.assertFalse(result.get('right_sidebar_hidden', False))
```

- [ ] **Step 2: Run tests to verify they fail**

```
docker compose exec app python manage.py test pipes.docs.tests.test_context_processor --settings pipes.settings.local
```
Expected: `ImportError` — module doesn't exist yet.

- [ ] **Step 3: Create `pipes/docs/context_processors.py`**

```python
from django.urls import reverse, NoReverseMatch

from pipes.docs.models import ViewSideDocBinding
from pipes.docs.utils import _is_orphaned

# View name prefixes that belong to Wagtail page rendering.
# ContextMixin already manages right_sidebar for these — don't override.
_WAGTAIL_VIEW_NAMES = {'wagtail_serve', 'wagtailcore_serve'}


def side_doc_context(request):
    resolver_match = getattr(request, 'resolver_match', None)
    view_name = getattr(resolver_match, 'view_name', None)
    if not view_name:
        return {}

    binding = (
        ViewSideDocBinding.objects
        .filter(view_name=view_name)
        .select_related('page')
        .first()
    )

    side_doc_page = binding.page if binding else None
    orphaned = _is_orphaned(binding) if binding else False

    ctx = {
        'side_doc_page': side_doc_page,
        'side_doc_view_name': view_name,
        'side_doc_binding_orphaned': orphaned,
    }

    # Only set right_sidebar_hidden for non-Wagtail views when there's nothing to show
    is_wagtail_view = view_name in _WAGTAIL_VIEW_NAMES
    if not is_wagtail_view and side_doc_page is None and not orphaned:
        if not (hasattr(request, 'user') and request.user.is_superuser):
            ctx['right_sidebar_hidden'] = True

    return ctx
```

- [ ] **Step 4: Register in `pipes/settings/base.py`**

In `TEMPLATES[0]['OPTIONS']['context_processors']`, add after `active_family_context`:

```python
"pipes.docs.context_processors.side_doc_context",
```

- [ ] **Step 5: Run tests to verify they pass**

```
docker compose exec app python manage.py test pipes.docs.tests.test_context_processor --settings pipes.settings.local
```
Expected: all 4 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/pipes/docs/context_processors.py pipes/pipes/settings/base.py
git add pipes/pipes/docs/tests/test_context_processor.py
git commit -m "feat(docs): add side_doc_context context processor"
```

---

## Task 4: Right Sidebar Endpoints + Base Template

**Files:**
- Create: `pipes/docs/views/__init__.py`
- Create: `pipes/docs/views/right_sidebar.py`
- Create: `pipes/docs/urls.py`
- Modify: `pipes/urls.py`
- Create: `pipes/docs/templates/partials/right-sidebar-content.html`
- Modify: `pipes/home/templates/base.html`
- Create: `pipes/docs/tests/test_sidebar_views.py` (right sidebar portion)

**Interfaces:**
- Consumes: `ViewSideDocBinding`, `SideDoc` from `pipes.docs.models`
- Produces: `POST /docs/sidebar/right/binding/` (upsert), `DELETE /docs/sidebar/right/binding/<view_name>/`, `GET /docs/sidebar/right/pages/`

- [ ] **Step 1: Write failing tests for right sidebar endpoints**

Create `pipes/docs/tests/test_sidebar_views.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Page, Site

from pipes.docs.models import SideDoc, ViewSideDocBinding


def create_side_doc(title="Test SideDoc"):
    root = Page.objects.filter(depth=1).first()
    if root is None:
        root = Page.add_root(title="Root", slug="root")
    page = root.add_child(instance=SideDoc(
        title=title,
        slug=title.lower().replace(' ', '-'),
        content='[]',
    ))
    page.save_revision().publish()
    return SideDoc.objects.get(pk=page.pk)


class RightSidebarBindingViewTest(TestCase):

    def setUp(self):
        self.superuser = User.objects.create_superuser('admin', 'a@b.com', 'pass')
        self.user = User.objects.create_user('regular', password='pass')
        self.side_doc = create_side_doc()

    def test_upsert_binding_requires_superuser(self):
        self.client.login(username='regular', password='pass')
        resp = self.client.post(reverse('docs:right_binding_upsert'), {
            'view_name': 'project_overview',
            'page_id': self.side_doc.pk,
        })
        self.assertEqual(resp.status_code, 403)

    def test_upsert_binding_creates_binding(self):
        self.client.login(username='admin', password='pass')
        resp = self.client.post(reverse('docs:right_binding_upsert'), {
            'view_name': 'project_overview',
            'page_id': self.side_doc.pk,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(ViewSideDocBinding.objects.filter(view_name='project_overview').exists())

    def test_delete_binding_requires_superuser(self):
        ViewSideDocBinding.objects.create(view_name='project_overview', page=self.side_doc)
        self.client.login(username='regular', password='pass')
        resp = self.client.delete(reverse('docs:right_binding_delete', args=['project_overview']))
        self.assertEqual(resp.status_code, 403)

    def test_delete_binding_removes_binding(self):
        ViewSideDocBinding.objects.create(view_name='project_overview', page=self.side_doc)
        self.client.login(username='admin', password='pass')
        resp = self.client.delete(reverse('docs:right_binding_delete', args=['project_overview']))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(ViewSideDocBinding.objects.filter(view_name='project_overview').exists())

    def test_right_pages_lists_side_docs(self):
        self.client.login(username='admin', password='pass')
        resp = self.client.get(reverse('docs:right_pages'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Test SideDoc')
```

- [ ] **Step 2: Run tests to verify they fail**

```
docker compose exec app python manage.py test pipes.docs.tests.test_sidebar_views --settings pipes.settings.local
```
Expected: `NoReverseMatch` — URLs not registered yet.

- [ ] **Step 3: Create `pipes/docs/views/__init__.py`** (empty)

```python
```

- [ ] **Step 4: Create `pipes/docs/views/right_sidebar.py`**

```python
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.views import View

from pipes.docs.models import SideDoc, ViewSideDocBinding


class RightPagesView(View):
    def get(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_pages': pages,
            'chooser_only': True,
        })


class RightBindingUpsertView(View):
    def post(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        view_name = request.POST.get('view_name', '').strip()
        page_id = request.POST.get('page_id')
        if not view_name or not page_id:
            return HttpResponse('Missing view_name or page_id', status=400)
        try:
            page = SideDoc.objects.get(pk=page_id, live=True)
        except SideDoc.DoesNotExist:
            return HttpResponse('SideDoc not found', status=404)
        ViewSideDocBinding.objects.update_or_create(
            view_name=view_name,
            defaults={'page': page},
        )
        binding = ViewSideDocBinding.objects.select_related('page').get(view_name=view_name)
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_page': binding.page,
            'side_doc_view_name': view_name,
            'side_doc_pages': pages,
        })


class RightBindingDeleteView(View):
    def delete(self, request, view_name):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        ViewSideDocBinding.objects.filter(view_name=view_name).delete()
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_page': None,
            'side_doc_view_name': view_name,
            'side_doc_pages': pages,
        })
```

- [ ] **Step 5: Create `pipes/docs/urls.py`**

```python
from django.urls import path
from pipes.docs.views.right_sidebar import (
    RightPagesView, RightBindingUpsertView, RightBindingDeleteView,
)

app_name = 'docs'

urlpatterns = [
    path('sidebar/right/pages/', RightPagesView.as_view(), name='right_pages'),
    path('sidebar/right/binding/', RightBindingUpsertView.as_view(), name='right_binding_upsert'),
    path('sidebar/right/binding/<str:view_name>/', RightBindingDeleteView.as_view(), name='right_binding_delete'),
]
```

- [ ] **Step 6: Register `pipes/docs/urls.py` in `pipes/urls.py`**

In `pipes/urls.py`, add before the Wagtail catch-all:

```python
path("docs/", include("pipes.docs.urls")),
```

The full relevant section becomes:
```python
urlpatterns = urlpatterns + [
    path("docs/", include("pipes.docs.urls")),
    path("docs/", include(wagtail_urls)),
]
```

- [ ] **Step 7: Create `pipes/docs/templates/partials/right-sidebar-content.html`**

```html
{% load wagtailcore_tags %}

{% if side_doc_binding_orphaned and request.user.is_superuser %}
  <div class="alert alert-warning mx-2 mt-2 small">
    <i class="fa-solid fa-triangle-exclamation me-1"></i>
    Orphaned binding: <code>{{ side_doc_view_name }}</code> — URL name no longer exists. Detach and reattach to fix.
  </div>
{% endif %}

{% if side_doc_page %}
  <div class="p-3 small side-doc-content">
    {{ side_doc_page.content }}
  </div>
{% endif %}

{% if request.user.is_superuser %}
  <div class="p-2 border-top mt-auto">
    <div class="small text-muted mb-1">
      <i class="fa-solid fa-circle-question me-1"></i>Attach help page
    </div>
    <form
      hx-post="{% url 'docs:right_binding_upsert' %}"
      hx-target="#right-sidebar-body"
      hx-swap="innerHTML"
    >
      {% csrf_token %}
      <input type="hidden" name="view_name" value="{{ side_doc_view_name }}">
      <select name="page_id" class="form-select form-select-sm mb-2">
        <option value="">— select a page —</option>
        {% for p in side_doc_pages %}
          <option value="{{ p.pk }}" {% if side_doc_page.pk == p.pk %}selected{% endif %}>{{ p.title }}</option>
        {% endfor %}
      </select>
      <button type="submit" class="btn btn-sm btn-primary w-100">Attach</button>
    </form>
    {% if side_doc_page %}
      <form
        hx-delete="{% url 'docs:right_binding_delete' side_doc_view_name %}"
        hx-target="#right-sidebar-body"
        hx-swap="innerHTML"
        class="mt-1"
      >
        {% csrf_token %}
        <button type="submit" class="btn btn-sm btn-outline-danger w-100">Detach</button>
      </form>
    {% endif %}
  </div>
{% endif %}
```

- [ ] **Step 8: Update `pipes/home/templates/base.html` right sidebar block**

Find the right sidebar section (around line 190). Replace:
```html
        <div id="right-sidebar" class="{% if not right_sidebar_expanded %}collapsed{% endif %}">
          <div id="right-sidebar-header">
            <button id="right-sidebar-close" aria-label="Toggle sidebar">
              <i id="right-sidebar-close-icon" class="fa-solid fa-circle-question"></i>
            </button>
          </div>
          {% block right_sidebar %}
          {% endblock right_sidebar %}
        </div>
```

With:
```html
        <div id="right-sidebar" class="{% if not right_sidebar_expanded %}collapsed{% endif %}">
          <div id="right-sidebar-header">
            <button id="right-sidebar-close" aria-label="Toggle sidebar">
              <i id="right-sidebar-close-icon" class="fa-solid fa-circle-question"></i>
            </button>
          </div>
          <div id="right-sidebar-body">
            {% block right_sidebar %}
              {% if side_doc_page or request.user.is_superuser %}
                {% include "partials/right-sidebar-content.html" with side_doc_pages=side_doc_pages %}
              {% endif %}
            {% endblock right_sidebar %}
          </div>
        </div>
```

Note: `side_doc_pages` is injected by adding it to the context processor in the next step.

- [ ] **Step 9: Inject `side_doc_pages` from context processor**

In `pipes/docs/context_processors.py`, update the return to include pages for the superuser chooser:

```python
def side_doc_context(request):
    resolver_match = getattr(request, 'resolver_match', None)
    view_name = getattr(resolver_match, 'view_name', None)
    if not view_name:
        return {}

    binding = (
        ViewSideDocBinding.objects
        .filter(view_name=view_name)
        .select_related('page')
        .first()
    )

    side_doc_page = binding.page if binding else None
    orphaned = _is_orphaned(binding) if binding else False

    ctx = {
        'side_doc_page': side_doc_page,
        'side_doc_view_name': view_name,
        'side_doc_binding_orphaned': orphaned,
        'side_doc_pages': [],
    }

    # Provide SideDoc list for superuser chooser
    if hasattr(request, 'user') and request.user.is_superuser:
        from pipes.docs.models import SideDoc
        ctx['side_doc_pages'] = list(SideDoc.objects.filter(live=True).order_by('title'))

    is_wagtail_view = view_name in _WAGTAIL_VIEW_NAMES
    if not is_wagtail_view and side_doc_page is None and not orphaned:
        if not (hasattr(request, 'user') and request.user.is_superuser):
            ctx['right_sidebar_hidden'] = True

    return ctx
```

- [ ] **Step 10: Run tests**

```
docker compose exec app python manage.py test pipes.docs.tests.test_sidebar_views --settings pipes.settings.local
```
Expected: all 5 right sidebar tests pass.

- [ ] **Step 11: Commit**

```bash
git add pipes/pipes/docs/views/__init__.py pipes/pipes/docs/views/right_sidebar.py
git add pipes/pipes/docs/urls.py pipes/pipes/urls.py
git add pipes/pipes/docs/context_processors.py
git add pipes/pipes/docs/templates/partials/right-sidebar-content.html
git add pipes/pipes/home/templates/base.html
git add pipes/pipes/docs/tests/test_sidebar_views.py
git commit -m "feat(docs): right sidebar SideDoc attachment with inline superuser chooser"
```

---

## Task 5: Left Sidebar Endpoints + SortableJS

**Files:**
- Download/vendor: `static/vendor/Sortable.min.js`
- Create: `pipes/docs/views/left_sidebar.py`
- Modify: `pipes/docs/urls.py`
- Create: `pipes/docs/templates/partials/left-sidebar-items.html`
- Rewrite: `pipes/docs/templates/docs-left-sidebar.html`
- Modify: `pipes/home/templates/base.html` (add SortableJS script tag)
- Expand: `pipes/docs/tests/test_sidebar_views.py` (left sidebar portion)

**Interfaces:**
- Consumes: `DocsMenu`, `DocsMenuItem`, `FullDoc` from `pipes.docs.models`
- Produces: `GET /docs/sidebar/left/pages/`, `POST /docs/sidebar/left/items/`, `PATCH /docs/sidebar/left/items/reorder/`, `DELETE /docs/sidebar/left/items/<id>/`

- [ ] **Step 1: Vendor SortableJS**

Download SortableJS 1.15.x minified build and save it:
```bash
curl -L https://cdn.jsdelivr.net/npm/sortablejs@1.15.3/Sortable.min.js -o static/vendor/Sortable.min.js
```

- [ ] **Step 2: Write failing tests for left sidebar endpoints**

Append to `pipes/docs/tests/test_sidebar_views.py`:

```python
from pipes.docs.models import DocsMenu, DocsMenuItem, FullDoc


def create_full_doc(title="Full Doc 1"):
    root = Page.objects.filter(depth=1).first()
    if root is None:
        root = Page.add_root(title="Root", slug="root")
    page = root.add_child(instance=FullDoc(
        title=title,
        slug=title.lower().replace(' ', '-'),
        content='[]',
    ))
    page.save_revision().publish()
    return FullDoc.objects.get(pk=page.pk)


def get_or_create_menu():
    menu, _ = DocsMenu.objects.get_or_create(name='Main', defaults={'slug': 'main'})
    return menu


class LeftSidebarViewTest(TestCase):

    def setUp(self):
        self.superuser = User.objects.create_superuser('admin2', 'b@b.com', 'pass')
        self.user = User.objects.create_user('regular2', password='pass')
        self.full_doc = create_full_doc()
        self.menu = get_or_create_menu()

    def test_left_pages_requires_superuser(self):
        self.client.login(username='regular2', password='pass')
        resp = self.client.get(reverse('docs:left_pages'))
        self.assertEqual(resp.status_code, 403)

    def test_left_pages_returns_full_docs(self):
        self.client.login(username='admin2', password='pass')
        resp = self.client.get(reverse('docs:left_pages'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Full Doc 1')

    def test_create_item_requires_superuser(self):
        self.client.login(username='regular2', password='pass')
        resp = self.client.post(reverse('docs:left_item_create'), {
            'name': 'My Link',
            'page_id': self.full_doc.pk,
        })
        self.assertEqual(resp.status_code, 403)

    def test_create_item_adds_menu_item(self):
        self.client.login(username='admin2', password='pass')
        resp = self.client.post(reverse('docs:left_item_create'), {
            'name': 'My Link',
            'page_id': self.full_doc.pk,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(DocsMenuItem.objects.filter(name='My Link').exists())

    def test_delete_item_requires_superuser(self):
        item = DocsMenuItem(name='X', link=self.full_doc, page=self.menu)
        self.menu.menuitems.add(item, bulk=False)
        self.client.login(username='regular2', password='pass')
        resp = self.client.delete(reverse('docs:left_item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_delete_item_removes_menu_item(self):
        item = DocsMenuItem(name='X', link=self.full_doc, page=self.menu)
        self.menu.menuitems.add(item, bulk=False)
        self.client.login(username='admin2', password='pass')
        resp = self.client.delete(reverse('docs:left_item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(DocsMenuItem.objects.filter(pk=item.pk).exists())
```

- [ ] **Step 3: Run tests to verify they fail**

```
docker compose exec app python manage.py test pipes.docs.tests.test_sidebar_views --settings pipes.settings.local
```
Expected: `NoReverseMatch` for `docs:left_pages`.

- [ ] **Step 4: Create `pipes/docs/views/left_sidebar.py`**

```python
import json

from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.views import View

from pipes.docs.models import DocsMenu, DocsMenuItem, FullDoc


def _get_or_create_menu():
    menu, _ = DocsMenu.objects.get_or_create(name='Main', defaults={'slug': 'main'})
    return menu


def _render_items(request):
    menu = _get_or_create_menu()
    items = menu.menuitems.select_related('link').order_by('sort_order')
    return render(request, 'partials/left-sidebar-items.html', {'menuitems': items})


class LeftPagesView(View):
    def get(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        pages = FullDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/left-sidebar-items.html', {
            'full_doc_pages': pages,
            'chooser_only': True,
        })


class LeftItemCreateView(View):
    def post(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        name = request.POST.get('name', '').strip()
        page_id = request.POST.get('page_id')
        if not name or not page_id:
            return HttpResponse('Missing name or page_id', status=400)
        try:
            page = FullDoc.objects.get(pk=page_id, live=True)
        except FullDoc.DoesNotExist:
            return HttpResponse('FullDoc not found', status=404)
        menu = _get_or_create_menu()
        max_order = menu.menuitems.count()
        item = DocsMenuItem(name=name, link=page, sort_order=max_order)
        menu.menuitems.add(item, bulk=False)
        return _render_items(request)


class LeftItemReorderView(View):
    def patch(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        try:
            data = json.loads(request.body)
            order = data.get('order', [])
        except (json.JSONDecodeError, AttributeError):
            return HttpResponse('Invalid JSON', status=400)
        for index, item_id in enumerate(order):
            DocsMenuItem.objects.filter(pk=item_id).update(sort_order=index)
        return _render_items(request)


class LeftItemDeleteView(View):
    def delete(self, request, item_id):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        DocsMenuItem.objects.filter(pk=item_id).delete()
        return _render_items(request)
```

- [ ] **Step 5: Update `pipes/docs/urls.py` to add left sidebar routes**

```python
from django.urls import path
from pipes.docs.views.right_sidebar import (
    RightPagesView, RightBindingUpsertView, RightBindingDeleteView,
)
from pipes.docs.views.left_sidebar import (
    LeftPagesView, LeftItemCreateView, LeftItemReorderView, LeftItemDeleteView,
)

app_name = 'docs'

urlpatterns = [
    # Right sidebar
    path('sidebar/right/pages/', RightPagesView.as_view(), name='right_pages'),
    path('sidebar/right/binding/', RightBindingUpsertView.as_view(), name='right_binding_upsert'),
    path('sidebar/right/binding/<str:view_name>/', RightBindingDeleteView.as_view(), name='right_binding_delete'),
    # Left sidebar
    path('sidebar/left/pages/', LeftPagesView.as_view(), name='left_pages'),
    path('sidebar/left/items/', LeftItemCreateView.as_view(), name='left_item_create'),
    path('sidebar/left/items/reorder/', LeftItemReorderView.as_view(), name='left_item_reorder'),
    path('sidebar/left/items/<int:item_id>/', LeftItemDeleteView.as_view(), name='left_item_delete'),
]
```

- [ ] **Step 6: Create `pipes/docs/templates/partials/left-sidebar-items.html`**

```html
{% if chooser_only %}
  {# Used by LeftPagesView to return full_doc list for the add-link form #}
  {% for p in full_doc_pages %}
    <option value="{{ p.pk }}">{{ p.title }}</option>
  {% endfor %}
{% else %}
  {% for item in menuitems %}
    <li
      class="nav-item mb-1 d-flex align-items-center"
      data-item-id="{{ item.pk }}"
    >
      {% if request.user.is_superuser %}
        <span class="drag-handle me-1" style="cursor:grab">
          <i class="fa-solid fa-grip-vertical text-muted small"></i>
        </span>
      {% endif %}
      <a href="{{ item.link.url }}" class="nav-link flex-grow-1 {% if page.slug == item.link.slug %}active{% endif %}">
        <i class="fa-regular fa-file-lines me-2"></i>{{ item.name }}
      </a>
      {% if request.user.is_superuser %}
        <button
          class="btn btn-link btn-sm text-danger p-0 ms-1"
          hx-delete="{% url 'docs:left_item_delete' item.pk %}"
          hx-target="#left-sidebar-items"
          hx-swap="innerHTML"
          aria-label="Remove"
        >
          <i class="fa-solid fa-xmark"></i>
        </button>
      {% endif %}
    </li>
  {% endfor %}
{% endif %}
```

- [ ] **Step 7: Rewrite `pipes/docs/templates/docs-left-sidebar.html`**

```html
{% load wagtailcore_tags %}

<div class="p-2 small">

  {# FullDoc Links #}
  <ul class="nav nav-pills flex-column" id="left-sidebar-items">
    {% include "partials/left-sidebar-items.html" with menuitems=menuitems %}
  </ul>

  {% if request.user.is_superuser %}
    <div class="mt-2" x-data="{ open: false }">
      <button class="btn btn-link btn-sm p-0 text-secondary" @click="open = !open">
        <i class="fa-solid fa-plus me-1"></i>Add Link
      </button>
      <form
        x-show="open"
        hx-post="{% url 'docs:left_item_create' %}"
        hx-target="#left-sidebar-items"
        hx-swap="innerHTML"
        class="mt-2"
        @htmx:after-request="open = false"
      >
        {% csrf_token %}
        <input type="text" name="name" placeholder="Link name" class="form-control form-control-sm mb-1" required>
        <select name="page_id" class="form-select form-select-sm mb-1" required>
          <option value="">— select page —</option>
          {% for p in full_doc_pages %}
            <option value="{{ p.pk }}">{{ p.title }}</option>
          {% endfor %}
        </select>
        <button type="submit" class="btn btn-sm btn-primary w-100">Add</button>
      </form>
    </div>
  {% endif %}

  <hr class="my-4">

  {# Schemas — auto-discovered, always visible #}
  <h5 class="ps-3 mb-3 left-sidebar-section-title">Schemas</h5>

  {% for family, entries in schema_registry.items %}
    <div class="mb-2">
      <button
        class="btn btn-link btn-sm p-0 ps-2 text-secondary w-100 text-start"
        data-bs-toggle="collapse"
        data-bs-target="#schema-family-{{ family }}"
      >
        <i class="fa-solid fa-chevron-down me-1 small"></i>{{ family|title }}
      </button>
      <div class="collapse show" id="schema-family-{{ family }}">
        <ul class="nav nav-pills flex-column ms-2 mt-1">
          {% for entry in entries %}
            <li class="nav-item mb-1">
              <a
                href="/docs/schemas/{{ family }}/{{ entry.name }}/"
                class="nav-link {% if request.path == '/docs/schemas/'|add:family|add:'/'|add:entry.name|add:'/' %}active{% endif %}"
              >
                <i class="fa-regular fa-rectangle-list me-2"></i>{{ entry.name }}
              </a>
            </li>
          {% endfor %}
        </ul>
      </div>
    </div>
  {% endfor %}

</div>
```

- [ ] **Step 8: Update `ContextMixin.get_context` to pass `schema_registry` and `full_doc_pages` to template**

In `pipes/docs/models.py`, update `ContextMixin.get_context`:

```python
from .schema_registry import SCHEMA_REGISTRY

class ContextMixin:

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context = self._set_sidebar_context(request, context)

        menu = DocsMenu.objects.first()
        menuitems = list(menu.menuitems.select_related('link').order_by('sort_order')) if menu else []
        context['menuitems'] = menuitems
        context['schema_registry'] = SCHEMA_REGISTRY

        # Provide FullDoc pages for superuser "Add Link" form
        if request.user.is_authenticated and request.user.is_superuser:
            context['full_doc_pages'] = list(FullDoc.objects.filter(live=True).order_by('title'))
        else:
            context['full_doc_pages'] = []

        return context
```

Also add the `FullDoc` forward-reference import at the top of the method body is fine since `FullDoc` is defined later in the same file — but it's cleaner to use `self.__class__` lookup. Instead, use a string reference via `Page`:

```python
        if request.user.is_authenticated and request.user.is_superuser:
            from pipes.docs.models import FullDoc as FD
            context['full_doc_pages'] = list(FD.objects.filter(live=True).order_by('title'))
```

Since `ContextMixin` is in the same file, just reference `FullDoc` directly (it's defined below — Python class bodies are executed top-to-bottom so this is fine at method call time, not definition time):

```python
        if request.user.is_authenticated and request.user.is_superuser:
            context['full_doc_pages'] = list(FullDoc.objects.filter(live=True).order_by('title'))
        else:
            context['full_doc_pages'] = []
```

- [ ] **Step 9: Add SortableJS to `base.html` and wire left sidebar drag-drop**

In `pipes/home/templates/base.html`, add after the existing vendor script tags (around line 315):

```html
<script src="{% static 'vendor/Sortable.min.js' %}"></script>
<script>
  document.addEventListener('DOMContentLoaded', function () {
    const itemsList = document.getElementById('left-sidebar-items');
    if (itemsList && document.body.dataset.superuser === '1') {
      Sortable.create(itemsList, {
        handle: '.drag-handle',
        animation: 150,
        onEnd: function (evt) {
          const items = [...itemsList.querySelectorAll('[data-item-id]')];
          const order = items.map(el => el.dataset.itemId);
          fetch('{% url "docs:left_item_reorder" %}', {
            method: 'PATCH',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1],
            },
            body: JSON.stringify({ order }),
          }).then(r => r.text()).then(html => {
            itemsList.innerHTML = html;
          });
        },
      });
    }
  });
</script>
```

And add `data-superuser` to the `<body>` tag:

```html
<body {% if request.user.is_superuser %}data-superuser="1"{% endif %}>
```

- [ ] **Step 10: Run all tests**

```
docker compose exec app python manage.py test pipes.docs.tests --settings pipes.settings.local
```
Expected: all tests pass.

- [ ] **Step 11: Commit**

```bash
git add static/vendor/Sortable.min.js
git add pipes/pipes/docs/views/left_sidebar.py pipes/pipes/docs/urls.py
git add pipes/pipes/docs/models.py
git add pipes/pipes/docs/templates/partials/left-sidebar-items.html
git add pipes/pipes/docs/templates/docs-left-sidebar.html
git add pipes/pipes/home/templates/base.html
git add pipes/pipes/docs/tests/test_sidebar_views.py
git commit -m "feat(docs): inline left sidebar management with SortableJS reorder"
```

---

## Task 6: Write ADR 0013

**Files:**
- Create: `docs/ADRs/0013-docs-design.md`
- Modify: `docs/claude/04-adrs-table.md`
- Modify: `CLAUDE.md` (update `catalog` → add `docs` entry in project structure + key domain apps)

- [ ] **Step 1: Create `docs/ADRs/0013-docs-design.md`**

```markdown
# ADR 0013 — Docs System Design

**Status:** Accepted  
**Updated:** 2026-06-29

## Context

The PIPES application includes a Wagtail-based documentation system at `/docs/`. Three capabilities were needed: auto-generated schema reference pages for all Pydantic models in `family/contrib/*/schemas/`, inline superuser management of the left sidebar FullDoc link list, and per-view right sidebar help content via a new `ViewSideDocBinding` model.

## Decision

**Schema auto-discovery:** At startup (`DocsConfig.ready()`), `pipes/docs/schema_registry.py` scans all `pipes/family/contrib/*/schemas/*.py` modules and collects every `BaseModel` subclass defined in that module (filtered by `cls.__module__`). Results are stored in a module-level `SCHEMA_REGISTRY` dict keyed by family name. `SchemaDoc` (Wagtail `RoutablePageMixin` page, `max_count=1`) serves `/docs/schemas/` (index) and `/docs/schemas/{family}/{class_name}/` (detail) using a single dynamic `@path` route. The old hardcoded `docs/registry.py` is deleted.

**Left sidebar inline management:** `DocsMenu`/`DocsMenuItem` models are retained (with `Orderable.sort_order`). The Wagtail `@register_snippet` on `DocsMenu` is removed. Superusers see drag-to-reorder handles (SortableJS, vendored at `static/vendor/Sortable.min.js`), per-item remove buttons, and an "Add Link" form, all within `docs-left-sidebar.html`. HTMX endpoints at `/docs/sidebar/left/` handle create, reorder, and delete. The schema section below the FullDoc links is generated from `SCHEMA_REGISTRY`, grouped by family, collapsible per family.

**Right sidebar SideDoc attachment:** `ViewSideDocBinding` (`db_table = pipes_docs_view_sidedoc_binding`) maps a Django URL name (e.g. `"project_overview"`) to a `SideDoc` page. The `side_doc_context` context processor (registered in `settings/base.py`) runs on every request and injects `side_doc_page`, `side_doc_view_name`, `side_doc_binding_orphaned`, and `side_doc_pages` into every template context. `base.html`'s right sidebar renders `side_doc_page.content` when a binding exists. Superusers always see an inline chooser (select + Attach/Detach buttons) in the right sidebar, backed by HTMX endpoints at `/docs/sidebar/right/`. When a binding's `view_name` no longer resolves (`NoReverseMatch`), superusers see a warning badge. The context processor avoids overriding `right_sidebar_hidden` for Wagtail page views (where `ContextMixin` already manages sidebar state). All inline management requires `request.user.is_superuser`.

## Consequences

- Schema docs are always in sync with code; new schemas appear automatically on next restart.
- `DocsMenu`/`DocsMenuItem` are still the data model but are no longer accessible via Wagtail Admin.
- Renaming a Django URL name (the `name=` parameter in `urls.py`) orphans any binding for that view; superusers see a warning badge and can reattach.
- Renaming a Python view class name has no effect on bindings.
```

- [ ] **Step 2: Update `docs/claude/04-adrs-table.md`**

Add to the ADR table:

```markdown
| 0013 | `docs/ADRs/0013-docs-design.md` | Docs system — schema auto-discovery from `family/contrib/*/schemas/*.py`; inline left sidebar FullDoc management (SortableJS, HTMX); right sidebar `ViewSideDocBinding` (URL-name key) with `side_doc_context` processor; superuser-only inline SideDoc chooser; orphaned binding warning |
```

- [ ] **Step 3: Update `CLAUDE.md` `docs` entry in key domain apps section**

Find the `docs` bullet in section 2 and update it to:

```
- `docs` — Wagtail CMS pages (served at `/docs/`); four page types: `HomeDoc`, `FullDoc`, `SideDoc`, `SchemaDoc`; `DocsMenu`/`DocsMenuItem` models drive left sidebar FullDoc links (inline superuser management via HTMX, no Wagtail snippet); `schema_registry.py` auto-discovers all `BaseModel` subclasses from `family/contrib/*/schemas/*.py` at startup — `SchemaDoc` serves index + detail routes dynamically; `ViewSideDocBinding` maps Django URL names → `SideDoc` pages; `side_doc_context` context processor injects bound SideDoc into every template; all inline management (left sidebar add/reorder/delete, right sidebar attach/detach) gated on `request.user.is_superuser`
```

- [ ] **Step 4: Commit**

```bash
git add docs/ADRs/0013-docs-design.md docs/claude/04-adrs-table.md CLAUDE.md
git commit -m "docs: add ADR 0013 for docs system design"
```
