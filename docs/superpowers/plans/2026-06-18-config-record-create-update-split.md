# Config Record Create/Update Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the monolithic `ConfigRecordCreateView` into a minimal `ConfigRecordCreateView` (new record only) and a new `ConfigRecordUpdateView` (edit/validate/submit for existing records) with clean `<id>/` URLs.

**Architecture:** `ConfigRecordCreateView` becomes a thin form that creates a `ConfigRecord` and redirects to the update view. `ConfigRecordUpdateView` handles all editing, validation, and submission logic. Each gets its own template. All `?id=` links throughout the app are replaced with the new `<id>/` URL pattern.

**Tech Stack:** Django class-based views, Django templates, CodeMirror (vendored), Bootstrap 5, HTMX (collaborators modal).

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Do not use `.venv` or pyenv — tests run in Docker
- URL names: `myproject_config_record_update` and `catalog_config_record_update` at `myproject/configs/<id>/` and `catalog/configs/<id>/`
- `_section_from_request` helper stays in `ConfigRecordListView.py` — imported by both views
- Submit logic moves wholesale from current `ConfigRecordCreateView` to `ConfigRecordUpdateView` — no logic changes
- The existing `?id=` pattern in tests must be updated to use new URL names

---

### Task 1: Add ConfigRecordUpdateView URL patterns

**Files:**
- Modify: `pipes/config/urls.py`
- Modify: `pipes/config/views/__init__.py`
- Create: `pipes/config/views/ConfigRecordUpdateView.py` (stub only — GET returns 404-safe, POST not yet handled)
- Test: `pipes/config/tests/test_config_record_update_view.py`

**Interfaces:**
- Produces: URL names `myproject_config_record_update` and `catalog_config_record_update` resolving to `ConfigRecordUpdateView`
- Produces: `ConfigRecordUpdateView` exported from `pipes.config.views`

- [ ] **Step 1: Write the failing test**

Create `pipes/config/tests/test_config_record_update_view.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.config.models import ConfigRecord
from pipes.family.models import Family


class ConfigRecordUpdateViewGetTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.record = ConfigRecord.objects.create(
            name='test-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )

    def test_url_resolves(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        self.assertIsNotNone(url)

    def test_get_returns_200(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_get_returns_404_for_missing_record(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': 99999})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view --settings pipes.settings.local
```

Expected: `NoReverseMatch: Reverse for 'myproject_config_record_update' not found`

- [ ] **Step 3: Create stub ConfigRecordUpdateView**

Create `pipes/config/views/ConfigRecordUpdateView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request


class ConfigRecordUpdateView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        section = _section_from_request(request)
        ctx = {
            'record': record,
            'section': section,
            'name': record.name,
            'fmt': record.format,
            'content': record.data or '',
            'right_sidebar_expanded': True,
        }
        return render(request, 'config-record-update.html', ctx)

    def post(self, request, pk, *args, **kwargs):
        # Implemented in Task 3
        from django.http import HttpResponse
        return HttpResponse(status=405)
```

- [ ] **Step 4: Create minimal config-record-update.html**

Create `pipes/config/templates/config-record-update.html`:

```html
{% extends "base.html" %}

{% block title %}{{ record.name }} | PIPES{% endblock title %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      {% if section == 'myproject' %}
        <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
        <li class="breadcrumb-item"><a href="{% url 'myproject_config_record_list' %}">Configs</a></li>
      {% elif section == 'catalog' %}
        <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
        <li class="breadcrumb-item"><a href="{% url 'catalog_config_record_list' %}">Configs</a></li>
      {% endif %}
      <li class="breadcrumb-item active" aria-current="page">{{ record.name }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% if section == 'catalog' %}
    {% include "catalog-left-sidebar.html" %}
  {% else %}
    {% include "myproject-left-sidebar.html" %}
  {% endif %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">
  <p class="text-muted">Update view — full template coming in Task 4.</p>
</div>
{% endblock content %}
```

- [ ] **Step 5: Export from views __init__ and register URLs**

In `pipes/config/views/__init__.py`, add:

```python
from .ConfigRecordAccessGroupAddView import ConfigRecordAccessGroupAddView
from .ConfigRecordAccessGroupRevokeView import ConfigRecordAccessGroupRevokeView
from .ConfigRecordCreateView import ConfigRecordCreateView
from .ConfigRecordDeleteView import ConfigRecordDeleteView
from .ConfigRecordListView import ConfigRecordListView
from .ConfigRecordUpdateView import ConfigRecordUpdateView
```

In `pipes/config/urls.py`, add the update URL patterns (import `ConfigRecordUpdateView` and add paths):

```python
from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
    ConfigRecordUpdateView,
)

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('myproject/configs/', ConfigRecordListView.as_view(), name='myproject_config_record_list'),
    path('myproject/configs/create/', ConfigRecordCreateView.as_view(), name='myproject_config_record_create'),
    path('myproject/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='myproject_config_record_update'),
    path('myproject/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='myproject_config_record_delete'),
    path('catalog/configs/', ConfigRecordListView.as_view(), name='catalog_config_record_list'),
    path('catalog/configs/create/', ConfigRecordCreateView.as_view(), name='catalog_config_record_create'),
    path('catalog/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='catalog_config_record_update'),
    path('catalog/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='catalog_config_record_delete'),
    path('configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
] + apipatterns
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view --settings pipes.settings.local
```

Expected: 4 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/config/views/ConfigRecordUpdateView.py pipes/config/views/__init__.py pipes/config/urls.py pipes/config/templates/config-record-update.html pipes/config/tests/test_config_record_update_view.py
git commit -m "feat: add ConfigRecordUpdateView stub with myproject/catalog URL patterns"
```

---

### Task 2: Simplify ConfigRecordCreateView — create-only, redirect to update

**Files:**
- Modify: `pipes/config/views/ConfigRecordCreateView.py`
- Modify: `pipes/config/templates/config-record-create.html`
- Test: `pipes/config/tests/test_config_record_create_view.py` (update existing)

**Interfaces:**
- Consumes: `myproject_config_record_update` / `catalog_config_record_update` URL names (from Task 1)
- Produces: on successful POST, redirects to `ConfigRecordUpdateView` for the new record's pk

- [ ] **Step 1: Write tests for the simplified create view**

Add to `pipes/config/tests/test_config_record_create_view.py` (keep the existing `ConfigRecordNoteDisplayTest` class, add new class below it):

```python
from django.urls import reverse as _reverse

class ConfigRecordCreateViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='creator', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.url = _reverse('myproject_config_record_create')

    def test_get_renders_create_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'Save &amp; Validate', response.content)

    def test_post_creates_record_and_redirects_to_update(self):
        response = self.client.post(self.url, {
            'name': 'my-config',
            'format': 'TOML',
            'content': '',
        })
        self.assertEqual(response.status_code, 302)
        record = ConfigRecord.objects.get(name='my-config')
        self.assertIn(str(record.pk), response['Location'])

    def test_post_missing_name_rerenders_form(self):
        response = self.client.post(self.url, {'name': '', 'format': 'TOML', 'content': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Name is required')

    def test_post_invalid_format_rerenders_form(self):
        response = self.client.post(self.url, {'name': 'cfg', 'format': 'XML', 'content': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Format must be one of')
```

- [ ] **Step 2: Run to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_create_view.ConfigRecordCreateViewTest --settings pipes.settings.local
```

Expected: failures (current view still does edit/submit logic).

- [ ] **Step 3: Rewrite ConfigRecordCreateView**

Replace the full contents of `pipes/config/views/ConfigRecordCreateView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        return render(request, 'config-record-create.html', {
            'section': section,
            'fmt': 'TOML',
        })

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        ctx = {'section': section, 'name': name, 'fmt': fmt, 'content': content}

        if not name:
            ctx['errors'] = ['Name is required.']
            return render(request, 'config-record-create.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            return render(request, 'config-record-create.html', ctx)

        family = request.session.get('active_family', 'default')
        record = ConfigRecord.objects.create(
            name=name,
            data=content,
            format=fmt,
            family=family,
            status=ConfigRecord.Status.DRAFT,
            is_catalog=(section == 'catalog'),
            created_by=request.user,
            updated_by=request.user,
        )

        update_url_name = 'catalog_config_record_update' if section == 'catalog' else 'myproject_config_record_update'
        return redirect(reverse(update_url_name, kwargs={'pk': record.pk}))
```

- [ ] **Step 4: Simplify config-record-create.html**

Replace the full contents of `pipes/config/templates/config-record-create.html` with a minimal create form (no CodeMirror, no submit button, no actions dropdown):

```html
{% extends "base.html" %}
{% load static %}

{% block title %}New Config | PIPES{% endblock title %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      {% if section == 'myproject' %}
        <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
        <li class="breadcrumb-item"><a href="{% url 'myproject_config_record_list' %}">Configs</a></li>
      {% elif section == 'catalog' %}
        <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
        <li class="breadcrumb-item"><a href="{% url 'catalog_config_record_list' %}">Configs</a></li>
      {% endif %}
      <li class="breadcrumb-item active" aria-current="page">New Config</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'vendor/codemirror/6.65.7/css/codemirror.min.css' %}">
  <link rel="stylesheet" href="{% static 'css/configs.css' %}">
{% endblock extra_styles %}

{% block left_sidebar %}
  {% if section == 'catalog' %}
    {% include "catalog-left-sidebar.html" %}
  {% else %}
    {% include "myproject-left-sidebar.html" %}
  {% endif %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">New Config</h4>
      <p class="text-muted small mb-0">Upload or paste a TOML, JSON, or YAML configuration file.</p>
    </div>
    <a href="{% if section == 'catalog' %}{% url 'catalog_config_record_list' %}{% else %}{% url 'myproject_config_record_list' %}{% endif %}" class="btn btn-outline-secondary">
      <i class="fa-solid fa-arrow-left me-1"></i>Back
    </a>
  </div>

  {% if errors %}
  <div class="alert alert-danger mb-4">
    <h6 class="alert-heading mb-2"><i class="fa-solid fa-circle-exclamation me-1"></i>Please fix the following errors:</h6>
    <ul class="mb-0 small ps-3">
      {% for error in errors %}
        <li>{{ error }}</li>
      {% endfor %}
    </ul>
  </div>
  {% endif %}

  <form method="post" enctype="multipart/form-data" id="config-form">
    {% csrf_token %}

    <div class="row g-4">

      <!-- Left column: form fields -->
      <div class="col-lg-4">

        <div class="mb-4">
          <label class="form-label fw-medium small">Upload File</label>
          <input type="file" class="d-none" id="id_config_file" name="config_file"
                 accept=".toml,.json,.yaml,.yml">
          <div class="file-upload-btn" id="file-upload-btn" onclick="document.getElementById('id_config_file').click()">
            <i class="fa-solid fa-arrow-up-from-bracket me-2"></i>
            <span id="file-upload-label">Choose a file&hellip;</span>
          </div>
          <div class="form-text">TOML, JSON, or YAML — auto-fills the editor.</div>
        </div>

        <div class="mb-4">
          <label class="form-label fw-medium small">Format <span class="text-danger">*</span></label>
          <div class="d-flex gap-2">
            <input type="radio" class="fmt-radio" name="format" id="fmt_toml" value="TOML" {% if fmt == 'TOML' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_toml"><i class="fa-solid fa-check fmt-check"></i>TOML</label>

            <input type="radio" class="fmt-radio" name="format" id="fmt_json" value="JSON" {% if fmt == 'JSON' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_json"><i class="fa-solid fa-check fmt-check"></i>JSON</label>

            <input type="radio" class="fmt-radio" name="format" id="fmt_yaml" value="YAML" {% if fmt == 'YAML' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_yaml"><i class="fa-solid fa-check fmt-check"></i>YAML</label>
          </div>
        </div>

        <div class="mb-4">
          <label for="id_name" class="form-label fw-medium small">Name <span class="text-danger">*</span></label>
          <input type="text" class="form-control" id="id_name" name="name"
                 value="{{ name|default:'' }}" placeholder="e.g. Solar Integration Study" required>
        </div>

        <div class="row g-2 text-center mt-5">
          <div class="col-12">
            <button type="submit" class="action-tile w-100">
              <i class="fa-solid fa-floppy-disk action-tile-icon"></i>
              <span class="action-tile-label">Create Config</span>
            </button>
            <div class="action-tile-help">Create a new configuration record</div>
          </div>
        </div>

      </div>

      <!-- Right column: editor -->
      <div class="col-lg-8">
        <label class="form-label fw-medium small">Configuration Content</label>
        <textarea id="id_content" name="content" class="form-control" style="display:none;">{{ content|default:'' }}</textarea>
        <div id="codemirror-editor"></div>
        <div class="form-text mt-1">Paste your config here, or upload a file on the left to populate this editor.</div>
      </div>

    </div>
  </form>

</div>
{% endblock content %}

{% block right_sidebar %}{% endblock right_sidebar %}

{% block extra_scripts %}
  <script src="{% static 'vendor/codemirror/6.65.7/js/codemirror.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.toml.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.javascript.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.yaml.min.js' %}"></script>
  <script>
    const textarea = document.getElementById('id_content');
    const modeMap = { TOML: 'toml', JSON: 'application/json', YAML: 'yaml' };
    function getSelectedFormat() {
      const checked = document.querySelector('input[name="format"]:checked');
      return checked ? checked.value : 'TOML';
    }
    const editor = CodeMirror(document.getElementById('codemirror-editor'), {
      value: "{{ content|default:''|escapejs }}",
      mode: modeMap[getSelectedFormat()] || 'toml',
      lineNumbers: true,
      indentWithTabs: false,
      tabSize: 2,
      lineWrapping: true,
      theme: 'default',
    });
    function fitEditorToFooter() {
      const cmEl = document.querySelector('#codemirror-editor .CodeMirror');
      const footer = document.querySelector('footer');
      if (!cmEl || !footer) return;
      const top = cmEl.getBoundingClientRect().top + window.scrollY;
      const footerTop = footer.getBoundingClientRect().top + window.scrollY;
      const height = Math.max(200, footerTop - top - 24);
      cmEl.style.height = height + 'px';
      editor.setSize(null, height);
    }
    fitEditorToFooter();
    window.addEventListener('resize', fitEditorToFooter);
    document.querySelectorAll('input[name="format"]').forEach(function(radio) {
      radio.addEventListener('change', function() {
        editor.setOption('mode', modeMap[this.value] || 'toml');
      });
    });
    document.getElementById('config-form').addEventListener('submit', function() {
      textarea.value = editor.getValue();
    });
    document.getElementById('id_config_file').addEventListener('change', function() {
      const label = document.getElementById('file-upload-label');
      const btn = document.getElementById('file-upload-btn');
      if (this.files[0]) {
        label.textContent = this.files[0].name;
        btn.classList.add('file-upload-btn-selected');
      } else {
        label.innerHTML = 'Choose a file&hellip;';
        btn.classList.remove('file-upload-btn-selected');
      }
      const file = this.files[0];
      if (!file) return;
      const ext = file.name.split('.').pop().toLowerCase();
      const extMap = { toml: 'TOML', json: 'JSON', yaml: 'YAML', yml: 'YAML' };
      if (extMap[ext]) {
        const radio = document.querySelector(`input[name="format"][value="${extMap[ext]}"]`);
        if (radio) radio.checked = true;
      }
      const nameInput = document.getElementById('id_name');
      if (!nameInput.value) {
        nameInput.value = file.name.replace(/\.[^/.]+$/, '');
      }
      const reader = new FileReader();
      reader.onload = function(e) {
        editor.setValue(e.target.result);
        editor.setOption('mode', modeMap[getSelectedFormat()] || 'toml');
      };
      reader.readAsText(file);
    });
  </script>
{% endblock extra_scripts %}
```

- [ ] **Step 5: Run create view tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_create_view --settings pipes.settings.local
```

Expected: all tests pass (both `ConfigRecordNoteDisplayTest` and `ConfigRecordCreateViewTest`).

**Note:** `ConfigRecordNoteDisplayTest.test_note_banner_shown_when_note_set` uses the old `?id=` URL — update it to use the update view URL:

```python
def test_note_banner_shown_when_note_set(self):
    config = ConfigRecord.objects.create(
        name='cfg', data='', format='TOML',
        status=ConfigRecord.Status.SUBMITTED,
        note="Project 'myproj' and all related entities deleted on 2026-06-11",
        created_by=self.user, updated_by=self.user,
    )
    url = reverse('myproject_config_record_update', kwargs={'pk': config.pk})
    response = self.client.get(url)
    self.assertContains(response, 'Project deleted:')
    self.assertContains(response, 'myproj')
```

- [ ] **Step 6: Commit**

```bash
git add pipes/config/views/ConfigRecordCreateView.py pipes/config/templates/config-record-create.html pipes/config/tests/test_config_record_create_view.py
git commit -m "feat: simplify ConfigRecordCreateView to create-only, redirect to update view"
```

---

### Task 3: Implement ConfigRecordUpdateView — save and submit logic

**Files:**
- Modify: `pipes/config/views/ConfigRecordUpdateView.py`

**Interfaces:**
- Consumes: `ConfigRecord`, `parse_config_content`, `get_validator_class`, `collaborators_context`, `CatalogEntry`, `Entity`, `EntityVersion`, `EntityRelationship`, `AccessRole`, `UserResourceBinding`
- Produces: `ConfigRecordUpdateView.post()` handles `action=save` (update + validate) and `action=submit` (full entity creation)

- [ ] **Step 1: Write tests for save and submit**

Add to `pipes/config/tests/test_config_record_update_view.py` (below the existing `ConfigRecordUpdateViewGetTest` class):

```python
import os


TOML_FIXTURE = open(
    os.path.join(os.path.dirname(__file__), 'data', 'test-project.toml')
).read()


class ConfigRecordUpdateViewPostTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u2', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.record = ConfigRecord.objects.create(
            name='upd-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_save_updates_record_name(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'renamed', 'format': 'TOML', 'content': '',
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.name, 'renamed')

    def test_save_with_valid_content_sets_validated_status(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

    def test_save_missing_name_returns_200_with_error(self):
        response = self.client.post(self.url, {
            'action': 'save', 'name': '', 'format': 'TOML', 'content': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Name is required')

    def test_submit_creates_project_entity_and_redirects(self):
        # First validate
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

        response = self.client.post(self.url, {
            'action': 'submit', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        self.assertIn('overview', response['Location'])
```

- [ ] **Step 2: Run to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view.ConfigRecordUpdateViewPostTest --settings pipes.settings.local
```

Expected: failures (POST returns 405 currently).

- [ ] **Step 3: Implement ConfigRecordUpdateView with full save + submit**

Replace the contents of `pipes/config/views/ConfigRecordUpdateView.py`:

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db import transaction, IntegrityError
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.access.utils import collaborators_context
from pipes.catalog.models import CatalogEntry
from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.utils import get_validator_class


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _update_url(section, pk):
    name = 'catalog_config_record_update' if section == 'catalog' else 'myproject_config_record_update'
    return reverse(name, kwargs={'pk': pk})


class ConfigRecordUpdateView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        section = _section_from_request(request)
        ctx = {
            'record': record,
            'section': section,
            'name': record.name,
            'fmt': record.format,
            'content': record.data or '',
            'right_sidebar_expanded': True,
        }
        if record.status == ConfigRecord.Status.SUBMITTED:
            ctx['linked_entity'] = record.entities.filter(kind='project').first()
        ctx.update(collaborators_context(request, record,
            add_url_name='config_record_access_group_add',
            revoke_url_name='config_record_access_group_revoke',
        ))
        return render(request, 'config-record-update.html', ctx)

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()
        action = request.POST.get('action', 'save')

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt

        ctx = {
            'record': record,
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'right_sidebar_expanded': True,
        }

        if not name:
            ctx['errors'] = ['Name is required.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if action == 'save':
            new_status = ConfigRecord.Status.DRAFT
            parse_errors = []
            validator = None
            if content:
                data, parse_errors = parse_config_content(content, fmt)
                if not parse_errors:
                    if 'type' not in data:
                        data['type'] = 'project'
                    family = record.family or 'default'
                    ValidatorClass = get_validator_class(family)
                    validator = ValidatorClass(data, kind='project')
                    if validator.validate():
                        new_status = ConfigRecord.Status.VALIDATED

            validation_errors = []
            if content:
                if parse_errors:
                    ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
                    ctx.update(collaborators_context(request, record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                    return render(request, 'config-record-update.html', ctx)
                elif validator and validator.errors:
                    validation_errors = [f'[{fmt}] {e}' for e in validator.errors]

            try:
                with transaction.atomic():
                    record.name = name
                    record.data = content
                    record.format = fmt
                    record.status = new_status
                    record.updated_by = request.user
                    record.save(update_fields=['name', 'data', 'format', 'status', 'updated_by', 'updated_at'])

                if new_status == ConfigRecord.Status.VALIDATED:
                    messages.success(request, f'"{name}" ({fmt}) saved and validated successfully. Ready to submit.')
                    return redirect(_update_url(section, record.pk))
                else:
                    if validation_errors:
                        ctx['errors'] = validation_errors
                    else:
                        messages.warning(request, f'"{name}" saved as draft — validation did not pass.')
                    ctx['record'] = record
                    ctx.update(collaborators_context(request, record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                    return render(request, 'config-record-update.html', ctx)

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        # Submit
        if not content:
            ctx['errors'] = ['Configuration content is required.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if 'type' not in data:
            data['type'] = 'project'

        family = record.family or 'default'
        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind='project')
        if not validator.validate():
            ctx['errors'] = [f'[{fmt}] {e}' for e in validator.errors]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if record.status not in (ConfigRecord.Status.VALIDATED, ConfigRecord.Status.SUBMITTED):
            ctx['errors'] = ['Please save and validate the config before submitting.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        try:
            with transaction.atomic():
                vd = validator.validated_data

                def _create_entity(kind, instance):
                    e = Entity.objects.create(
                        family=family, kind=kind, name=instance.name, created_by=request.user,
                    )
                    EntityVersion.objects.create(
                        entity=e, version=1, schema_version='v1',
                        metadata=instance.model_dump(mode='json'),
                        is_current=True, created_by=request.user,
                    )
                    record.entities.add(e)
                    return e

                def _link(source, label, target):
                    EntityRelationship.objects.create(
                        source=source, target=target, label=label, created_by=request.user,
                    )

                project_entity = _create_entity('project', vd['project'])
                admin_role = AccessRole.objects.filter(name='Admin').first()
                if admin_role:
                    UserResourceBinding.objects.get_or_create(
                        user=request.user,
                        content_type=ContentType.objects.get_for_model(Entity),
                        object_id=project_entity.pk,
                        defaults={'role': admin_role},
                    )

                run_entities = {}
                for pr in vd['project_runs']:
                    run_entity = _create_entity('project_run', pr)
                    run_entities[pr.name] = run_entity
                    _link(project_entity, 'runs', run_entity)

                model_entities = {}
                for run_instance, model_instance in [
                    (run, m)
                    for run in vd['project_runs']
                    for m in validator._run_models.get(run.name, [])
                ]:
                    model_entity = _create_entity('model', model_instance)
                    model_entities[(run_instance.name, model_instance.name)] = model_entity
                    _link(run_entities[run_instance.name], 'requires', model_entity)

                team_entities = {}
                for t in vd['teams']:
                    team_entity = _create_entity('team', t)
                    team_entities[t.name] = team_entity
                    _link(project_entity, '_contains', team_entity)

                for (run_name, model_name), model_entity in model_entities.items():
                    model_schema = next((m for m in vd['models'] if m.name == model_name), None)
                    if model_schema and model_schema.modeling_team in team_entities:
                        _link(team_entities[model_schema.modeling_team], 'affiliated', model_entity)

                for run_instance in vd['project_runs']:
                    run_model_entities = {
                        mn: ent
                        for (rn, mn), ent in model_entities.items()
                        if rn == run_instance.name
                    }
                    for entry in run_instance.topology:
                        from_entity = run_model_entities.get(entry.from_model)
                        to_entity = run_model_entities.get(entry.to_model)
                        if from_entity and to_entity and from_entity.pk != to_entity.pk:
                            rel, created = EntityRelationship.objects.get_or_create(
                                source=from_entity, target=to_entity, label='handoff',
                                defaults={
                                    'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                                    'created_by': request.user,
                                },
                            )
                            if not created:
                                existing = rel.metadata.get('handoffs', [])
                                rel.metadata = {"handoffs": existing + [h.model_dump() for h in entry.handoffs]}
                                rel.save(update_fields=['metadata'])

                record.status = ConfigRecord.Status.SUBMITTED
                record.save(update_fields=['status'])

                if record.is_catalog:
                    CatalogEntry.objects.create(
                        entity=project_entity,
                        entity_version=EntityVersion.objects.get(entity=project_entity, is_current=True),
                        catalog_version=1,
                        published_by=request.user,
                    )

                total = 1 + len(vd['project_runs']) + len(vd['models']) + len(vd['teams'])
                messages.success(request, f'Config submitted and {total} entit{"y" if total == 1 else "ies"} created successfully.')
                return redirect(reverse('project_overview', kwargs={'pk': project_entity.pk}))

        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)
        except Exception as e:
            ctx['errors'] = [f'Unexpected error: {str(e)}']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)
```

- [ ] **Step 4: Run update view tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordUpdateView.py pipes/config/tests/test_config_record_update_view.py
git commit -m "feat: implement ConfigRecordUpdateView save and submit logic"
```

---

### Task 4: Build config-record-update.html — full editor template

**Files:**
- Modify: `pipes/config/templates/config-record-update.html`

**Interfaces:**
- Consumes context: `record` (ConfigRecord), `section`, `name`, `fmt`, `content`, `errors`, `linked_entity`, `collaborator_rows`, `is_admin`

- [ ] **Step 1: Replace stub with full update template**

Replace the full contents of `pipes/config/templates/config-record-update.html` with the full editor template (extracted from the original `config-record-create.html`, with `{% if record %}` branches removed since this template is always for an existing record, and the form action pointed to the update URL):

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ record.name }} | PIPES{% endblock title %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      {% if section == 'myproject' %}
        <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
        <li class="breadcrumb-item"><a href="{% url 'myproject_config_record_list' %}">Configs</a></li>
      {% elif section == 'catalog' %}
        <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
        <li class="breadcrumb-item"><a href="{% url 'catalog_config_record_list' %}">Configs</a></li>
      {% endif %}
      <li class="breadcrumb-item active" aria-current="page">{{ record.name }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'vendor/codemirror/6.65.7/css/codemirror.min.css' %}">
  <link rel="stylesheet" href="{% static 'css/configs.css' %}">
{% endblock extra_styles %}

{% block left_sidebar %}
  {% if section == 'catalog' %}
    {% include "catalog-left-sidebar.html" %}
  {% else %}
    {% include "myproject-left-sidebar.html" %}
  {% endif %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">
        {{ record.name }}
        {% if record.status == 'SUBMITTED' %}
          <span class="badge ms-2" style="background-color:#0079C2; font-size:0.65rem; vertical-align:middle;">Submitted</span>
        {% elif record.status == 'VALIDATED' %}
          <span class="badge ms-2" style="background-color:#7DA544; font-size:0.65rem; vertical-align:middle;">Validated</span>
        {% else %}
          <span class="badge bg-secondary ms-2" style="font-size:0.65rem; vertical-align:middle;">Draft</span>
        {% endif %}
      </h4>
      <p class="text-muted small mb-0">View or edit this configuration record.</p>
    </div>
    <div class="d-flex gap-2 align-items-center">
      <a href="{% if section == 'catalog' %}{% url 'catalog_config_record_list' %}{% else %}{% url 'myproject_config_record_list' %}{% endif %}" class="btn btn-outline-secondary">
        <i class="fa-solid fa-arrow-left me-1"></i>Back
      </a>
      <div class="dropdown">
        <button class="btn btn-outline-secondary dropdown-toggle" type="button"
                data-bs-toggle="dropdown" aria-expanded="false">
          <i class="fa-solid fa-gear me-1" style="color:#0079C2;"></i>Actions
        </button>
        <ul class="dropdown-menu dropdown-menu-end shadow" style="min-width:220px;">

          {% if linked_entity %}
          <li><h6 class="dropdown-header text-uppercase" style="font-size:0.65rem;letter-spacing:0.05em;">{{ kind_labels_singular.project|default:"Project" }}</h6></li>
          <li>
            <a class="dropdown-item" href="{% url 'project_overview' linked_entity.pk %}">
              <i class="fa-solid fa-arrow-up-right-from-square me-2" style="color:#0079C2;"></i>Go to {{ kind_labels_singular.project|default:"Project" }}
            </a>
          </li>
          <li><hr class="dropdown-divider"></li>
          {% endif %}

          <li><h6 class="dropdown-header text-uppercase" style="font-size:0.65rem;letter-spacing:0.05em;">Access</h6></li>
          <li>
            {% if is_admin %}
            <a class="dropdown-item" href="#" data-bs-toggle="modal" data-bs-target="#collaboratorsModal">
              <i class="fa-solid fa-users me-2" style="color:#0079C2;"></i>Manage Access
            </a>
            {% else %}
            <a class="dropdown-item disabled text-muted" href="#" tabindex="-1">
              <i class="fa-solid fa-users me-2" style="color:#626D72;"></i>Manage Access
            </a>
            {% endif %}
          </li>

          {% if record.status != 'SUBMITTED' or record.note %}
          <li><hr class="dropdown-divider"></li>
          <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
          <li>
            <a class="dropdown-item text-danger" href="#" data-bs-toggle="modal" data-bs-target="#deleteModal">
              <i class="fa-solid fa-trash me-2"></i>Delete Config
            </a>
          </li>
          {% endif %}

        </ul>
      </div>
    </div>
  </div>

  <div class="modal fade" id="deleteModal" tabindex="-1" aria-labelledby="deleteModalLabel" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title" id="deleteModalLabel"><i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Config Record</h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body small">
          Are you sure you want to delete <strong>{{ record.name }}</strong>? This action cannot be undone.
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
          <form method="post" action="{% if section == 'catalog' %}{% url 'catalog_config_record_delete' record.pk %}{% else %}{% url 'myproject_config_record_delete' record.pk %}{% endif %}">
            {% csrf_token %}
            <button type="submit" class="btn btn-danger btn-sm"><i class="fa-solid fa-trash me-1"></i>Delete</button>
          </form>
        </div>
      </div>
    </div>
  </div>

  {% if record.note %}
  <div class="alert alert-warning alert-dismissible fade show d-flex align-items-start gap-2 mb-4" role="alert">
    <i class="fa-solid fa-triangle-exclamation mt-1 flex-shrink-0" style="color:#EE9521;"></i>
    <div><strong>Project deleted:</strong> {{ record.note }}</div>
    <button type="button" class="btn-close ms-auto" data-bs-dismiss="alert" aria-label="Close"></button>
  </div>
  {% endif %}

  {% if errors %}
  <div class="alert alert-danger mb-4">
    <h6 class="alert-heading mb-2"><i class="fa-solid fa-circle-exclamation me-1"></i>Please fix the following errors:</h6>
    <ul class="mb-0 small ps-3">
      {% for error in errors %}<li>{{ error }}</li>{% endfor %}
    </ul>
  </div>
  {% endif %}

  <form method="post" enctype="multipart/form-data" id="config-form">
    {% csrf_token %}

    <div class="row g-4">

      <div class="col-lg-4">

        <div class="mb-4">
          <label class="form-label fw-medium small">Upload File</label>
          <input type="file" class="d-none" id="id_config_file" name="config_file" accept=".toml,.json,.yaml,.yml">
          <div class="file-upload-btn" id="file-upload-btn" onclick="document.getElementById('id_config_file').click()">
            <i class="fa-solid fa-arrow-up-from-bracket me-2"></i>
            <span id="file-upload-label">Choose a file&hellip;</span>
          </div>
          <div class="form-text">TOML, JSON, or YAML — auto-fills the editor.</div>
        </div>

        <div class="mb-4">
          <label class="form-label fw-medium small">Format <span class="text-danger">*</span></label>
          <div class="d-flex gap-2">
            <input type="radio" class="fmt-radio" name="format" id="fmt_toml" value="TOML" {% if fmt == 'TOML' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_toml">
              <i class="fa-solid fa-check fmt-check"></i>
              <span {% if record.format == 'TOML' %}class="fmt-origin-text" title="Original format"{% endif %}>TOML</span>
            </label>
            <input type="radio" class="fmt-radio" name="format" id="fmt_json" value="JSON" {% if fmt == 'JSON' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_json">
              <i class="fa-solid fa-check fmt-check"></i>
              <span {% if record.format == 'JSON' %}class="fmt-origin-text" title="Original format"{% endif %}>JSON</span>
            </label>
            <input type="radio" class="fmt-radio" name="format" id="fmt_yaml" value="YAML" {% if fmt == 'YAML' %}checked{% endif %} autocomplete="off">
            <label class="fmt-tile" for="fmt_yaml">
              <i class="fa-solid fa-check fmt-check"></i>
              <span {% if record.format == 'YAML' %}class="fmt-origin-text" title="Original format"{% endif %}>YAML</span>
            </label>
          </div>
        </div>

        <div class="mb-4">
          <label for="id_name" class="form-label fw-medium small">Name <span class="text-danger">*</span></label>
          <input type="text" class="form-control" id="id_name" name="name"
                 value="{{ name|default:'' }}" placeholder="e.g. Solar Integration Study" required
                 {% if record.status == 'SUBMITTED' %}disabled{% endif %}>
        </div>

        <div class="row g-2 text-center mt-5">
          <div class="col-6">
            <button type="submit" name="action" value="save" class="action-tile w-100"
                    {% if record.status == 'SUBMITTED' %}disabled{% endif %}>
              <i class="fa-solid fa-floppy-disk action-tile-icon"></i>
              <span class="action-tile-label">Save &amp; Validate Config</span>
            </button>
            <div class="action-tile-help">Save and validate project configuration data</div>
          </div>
          <div class="col-6">
            {% if record.status == 'SUBMITTED' %}
            <button type="submit" name="action" value="submit" class="action-tile action-tile-submit w-100" disabled title="Already submitted">
            {% elif record.status != 'VALIDATED' %}
            <button type="submit" name="action" value="submit" class="action-tile action-tile-submit w-100" disabled title="Save and validate first">
            {% else %}
            <button type="submit" name="action" value="submit" class="action-tile action-tile-submit w-100">
            {% endif %}
              <i class="fa-solid fa-paper-plane action-tile-icon"></i>
              <span class="action-tile-label">Submit &amp; Create {{ kind_labels_singular.project|default:"Project" }}</span>
            </button>
            <div class="action-tile-help">Submit and create a new {{ kind_labels_singular.project|default:"project" }} from this config</div>
          </div>
        </div>

        <hr class="my-5">
        <div class="mb-1">
          <h6 class="fw-semibold mb-0"><i class="fa-solid fa-users me-2"></i>Collaborators</h6>
        </div>
        <p class="text-muted small mb-3">People granted access to view or edit this configuration record.</p>
        {% if collaborator_rows %}
        <div class="table-responsive">
          <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
            <thead>
              <tr>
                <th scope="col">Email</th>
                <th scope="col">Full Name</th>
                <th scope="col">Group</th>
                <th scope="col">Role</th>
              </tr>
            </thead>
            <tbody>
              {% for row in collaborator_rows %}
              <tr>
                <td>{{ row.user.email }}</td>
                <td>{{ row.user.get_full_name|default:"—" }}</td>
                <td>{{ row.group.name|default:"—" }}</td>
                <td>
                  {% with rn=row.role.name %}
                  <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Owner' or rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">{{ rn }}</span>
                  {% endwith %}
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
        {% else %}
        <p class="text-muted small mb-0">No collaborators yet.</p>
        {% endif %}
        {% if not is_admin %}
        <p class="text-muted small mt-2 mb-0">Only Admins can manage collaborators.</p>
        {% endif %}

      </div>

      <div class="col-lg-8">
        <label class="form-label fw-medium small">Configuration Content <span class="text-danger">*</span></label>
        <textarea id="id_content" name="content" class="form-control" style="display:none;">{{ content|default:'' }}</textarea>
        <div id="codemirror-editor"></div>
        <div class="form-text mt-1">Paste your config here, or upload a file on the left to populate this editor.</div>
      </div>

    </div>
  </form>

  {% if is_admin %}
  <div class="modal fade" id="collaboratorsModal" tabindex="-1" aria-labelledby="collaboratorsModalLabel" aria-hidden="true"
       x-data="{ changed: false }"
       @htmx:after-request.window="changed = true">
    <div class="modal-dialog modal-dialog-centered modal-dialog-scrollable" style="max-width:520px;">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title fw-semibold" id="collaboratorsModalLabel">
            <i class="fa-solid fa-users me-2"></i>Collaborators
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body">
          {% include "partials/collaborators.html" %}
        </div>
      </div>
    </div>
  </div>
  <script>
    document.getElementById('collaboratorsModal').addEventListener('hidden.bs.modal', function () {
      const el = this;
      if (el._x_dataStack && el._x_dataStack[0].changed) {
        window.location.reload();
      }
    });
  </script>
  {% endif %}

</div>
{% endblock content %}

{% block right_sidebar %}{% endblock right_sidebar %}

{% block extra_scripts %}
  <script src="{% static 'vendor/codemirror/6.65.7/js/codemirror.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.toml.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.javascript.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.yaml.min.js' %}"></script>
  <script>
    const textarea = document.getElementById('id_content');
    const modeMap = { TOML: 'toml', JSON: 'application/json', YAML: 'yaml' };
    function getSelectedFormat() {
      const checked = document.querySelector('input[name="format"]:checked');
      return checked ? checked.value : 'TOML';
    }
    function contentMatchesFormat(content, fmt) {
      const s = content.trimStart();
      if (fmt === 'JSON') { try { JSON.parse(content); return true; } catch (e) { return false; } }
      if (fmt === 'TOML') { return !(s.startsWith('{') || s.startsWith('[')); }
      if (fmt === 'YAML') { return !(s.startsWith('{') || s.startsWith('[')); }
      return true;
    }
    function resolveMode(fmt, content) {
      return contentMatchesFormat(content, fmt) ? (modeMap[fmt] || 'toml') : 'null';
    }
    const isSubmitted = {% if record.status == 'SUBMITTED' %}true{% else %}false{% endif %};
    const editor = CodeMirror(document.getElementById('codemirror-editor'), {
      value: "{{ content|default:''|escapejs }}",
      mode: resolveMode(getSelectedFormat(), "{{ content|default:''|escapejs }}"),
      lineNumbers: true,
      indentWithTabs: false,
      tabSize: 2,
      lineWrapping: true,
      theme: 'default',
      readOnly: isSubmitted,
    });
    function fitEditorToFooter() {
      const cmEl = document.querySelector('#codemirror-editor .CodeMirror');
      const footer = document.querySelector('footer');
      if (!cmEl || !footer) return;
      const top = cmEl.getBoundingClientRect().top + window.scrollY;
      const footerTop = footer.getBoundingClientRect().top + window.scrollY;
      const height = Math.max(200, footerTop - top - 24);
      cmEl.style.height = height + 'px';
      editor.setSize(null, height);
    }
    fitEditorToFooter();
    window.addEventListener('resize', fitEditorToFooter);
    document.querySelectorAll('input[name="format"]').forEach(function(radio) {
      radio.addEventListener('change', function() {
        editor.setOption('mode', resolveMode(this.value, editor.getValue()));
      });
    });
    document.getElementById('config-form').addEventListener('submit', function() {
      textarea.value = editor.getValue();
    });
    document.getElementById('id_config_file').addEventListener('change', function() {
      const label = document.getElementById('file-upload-label');
      const btn = document.getElementById('file-upload-btn');
      if (this.files[0]) {
        label.textContent = this.files[0].name;
        btn.classList.add('file-upload-btn-selected');
      } else {
        label.innerHTML = 'Choose a file&hellip;';
        btn.classList.remove('file-upload-btn-selected');
      }
      const file = this.files[0];
      if (!file) return;
      const ext = file.name.split('.').pop().toLowerCase();
      const extMap = { toml: 'TOML', json: 'JSON', yaml: 'YAML', yml: 'YAML' };
      if (extMap[ext]) {
        const radio = document.querySelector(`input[name="format"][value="${extMap[ext]}"]`);
        if (radio) radio.checked = true;
      }
      const nameInput = document.getElementById('id_name');
      if (!nameInput.value) { nameInput.value = file.name.replace(/\.[^/.]+$/, ''); }
      const reader = new FileReader();
      reader.onload = function(e) {
        editor.setValue(e.target.result);
        editor.setOption('mode', resolveMode(getSelectedFormat(), e.target.result));
      };
      reader.readAsText(file);
    });
  </script>
{% endblock extra_scripts %}
```

- [ ] **Step 2: Run all config tests**

```bash
docker compose exec app python manage.py test pipes.config --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add pipes/config/templates/config-record-update.html
git commit -m "feat: add full config-record-update.html template with editor, validate, submit"
```

---

### Task 5: Update all ?id= links to use new update URL

**Files:**
- Modify: `pipes/config/templates/config-record-list.html`
- Modify: `pipes/family/templates/project/project-overview.html`
- Modify: `pipes/project/templates/myproject-left-sidebar.html`
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html`

**Interfaces:**
- Consumes: `myproject_config_record_update` and `catalog_config_record_update` URL names (from Task 1)

- [ ] **Step 1: Update config-record-list.html Name column link**

In `pipes/config/templates/config-record-list.html`, replace the Name column link:

```html
{# Old: #}
<td class="ps-4 fw-medium"><a href="{% if section == 'catalog' %}{% url 'catalog_config_record_create' %}{% else %}{% url 'myproject_config_record_create' %}{% endif %}?id={{ record.pk }}">{{ record.name }}</a></td>

{# New: #}
<td class="ps-4 fw-medium"><a href="{% if section == 'catalog' %}{% url 'catalog_config_record_update' record.pk %}{% else %}{% url 'myproject_config_record_update' record.pk %}{% endif %}">{{ record.name }}</a></td>
```

- [ ] **Step 2: Update project-overview.html config link**

In `pipes/family/templates/project/project-overview.html`, replace:

```html
{# Old: #}
<a href="{% url 'myproject_config_record_create' %}?id={{ cfg.pk }}" class="btn btn-sm btn-outline-secondary ms-2" title="View config">

{# New: #}
<a href="{% url 'myproject_config_record_update' cfg.pk %}" class="btn btn-sm btn-outline-secondary ms-2" title="View config">
```

- [ ] **Step 3: Update sidebar active state checks**

In `pipes/project/templates/myproject-left-sidebar.html`, update the active class check for Configs to include the update URL name:

```html
{# Old: #}
class="nav-link {% if request.resolver_match.url_name == 'myproject_config_record_list' or request.resolver_match.url_name == 'myproject_config_record_create' %}active{% endif %}"

{# New: #}
class="nav-link {% if request.resolver_match.url_name == 'myproject_config_record_list' or request.resolver_match.url_name == 'myproject_config_record_create' or request.resolver_match.url_name == 'myproject_config_record_update' %}active{% endif %}"
```

In `pipes/catalog/templates/catalog-left-sidebar.html`, update the active class check for Configs:

```html
{# Old: #}
class="nav-link {% if request.resolver_match.url_name == 'catalog_config_record_list' or request.resolver_match.url_name == 'catalog_config_record_create' %}active{% endif %}"

{# New: #}
class="nav-link {% if request.resolver_match.url_name == 'catalog_config_record_list' or request.resolver_match.url_name == 'catalog_config_record_create' or request.resolver_match.url_name == 'catalog_config_record_update' %}active{% endif %}"
```

- [ ] **Step 4: Run the full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass, no regressions.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/templates/config-record-list.html pipes/family/templates/project/project-overview.html pipes/project/templates/myproject-left-sidebar.html pipes/catalog/templates/catalog-left-sidebar.html
git commit -m "feat: update all config ?id= links to use config_record_update URL"
```

---

## Self-Review

**Spec coverage:**
- ✅ `ConfigRecordCreateView` create-only, redirects to update — Task 2
- ✅ `ConfigRecordUpdateView` GET loads by pk, 404 if missing — Task 1 + 3
- ✅ `ConfigRecordUpdateView` POST save (validate/draft) — Task 3
- ✅ `ConfigRecordUpdateView` POST submit (entity creation) — Task 3
- ✅ URLs `myproject/configs/<id>/` and `catalog/configs/<id>/` — Task 1
- ✅ `config-record-create.html` simplified — Task 2
- ✅ `config-record-update.html` full editor — Task 4
- ✅ `config-record-list.html` Name link updated — Task 5
- ✅ `project-overview.html` config link updated — Task 5
- ✅ Sidebar active state includes update URL — Task 5
- ✅ Existing note banner test updated to use update URL — Task 2

**Placeholder scan:** No TBDs. All code blocks complete with real implementation.

**Type consistency:** `ConfigRecordUpdateView` uses `pk` kwarg throughout. `_update_url(section, pk)` matches its callsites. `collaborators_context` signature unchanged from current codebase.
