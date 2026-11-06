# Config Create/Edit Layout Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the config create and edit pages to a two-column layout; add a blocking input-method modal on create; add a right-column sidebar with Collaborators and Comments on the edit page.

**Architecture:** Four independent tasks. (1) Comment add/delete views + URL wiring. (2) Comments partial template + update view context. (3) Edit/update page layout refactor. (4) Create page layout refactor with gating modal. CSS changes are folded into tasks 3 and 4 where they're used.

**Tech Stack:** Django CBVs, Bootstrap 5, HTMX, CodeMirror 6.65.7, `django.contrib.contenttypes` GenericForeignKey (already used by `Comment`).

## Global Constraints

- Run tests: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- Soft-delete only: set `comment.is_removed = True`, never hard-delete.
- Add comment: Contributor+ (`min_level=2`) on the `ConfigRecord`. Delete: comment author OR Admin (`min_level=4`).
- HTMX views must return `HttpResponseBadRequest` if `HX-Request` header is absent.
- The `_comments_panel.html` partial's outermost element must be `<div id="comments-panel">` — required by `hx-swap="outerHTML"`.
- No new migrations needed (`Comment` model and `ConfigRecord.comments` `GenericRelation` already exist).

---

## Task 1: Comment Add/Delete Views + URL Wiring

**Files:**
- Create: `pipes/config/views/ConfigCommentAddView.py`
- Create: `pipes/config/views/ConfigCommentDeleteView.py`
- Modify: `pipes/config/views/__init__.py`
- Modify: `pipes/config/urls.py`
- Create: `pipes/config/tests/test_comment_views.py`

**Interfaces:**
- Produces:
  - `config_comment_add` URL: `POST /configs/<int:pk>/comments/add/` → renders `partials/_comments_panel.html`
  - `config_comment_delete` URL: `POST /configs/comments/<int:comment_pk>/delete/` → renders `partials/_comments_panel.html`
  - Both views accept a `_comments_context(record, user)` helper (defined in `ConfigCommentAddView.py`, imported by delete view) that returns `{'record': record, 'comments': <queryset>, 'is_admin': <bool>}`

---

- [ ] **Step 1: Write the failing tests**

Create `pipes/config/tests/test_comment_views.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord


def _bind_user_to_config(user, config, role_name):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': {
        'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Admin': 4
    }.get(role_name, 1)})
    group, _ = AccessGroup.objects.get_or_create(name=f'grp-{user.pk}-{role_name}', defaults={'created_by': user})
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(ConfigRecord)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=config.pk)


class ConfigCommentAddViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('contrib', 'c@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.user
        )
        _bind_user_to_config(self.user, self.config, 'Contributor')
        self.client.force_login(self.user)
        self.url = reverse('config_comment_add', kwargs={'pk': self.config.pk})

    def test_add_comment_creates_record(self):
        resp = self.client.post(self.url, {'content': 'hello world'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Comment.objects.filter(object_id=self.config.pk, is_removed=False).count(), 1)

    def test_add_comment_requires_htmx_header(self):
        resp = self.client.post(self.url, {'content': 'hello'})
        self.assertEqual(resp.status_code, 400)

    def test_add_comment_requires_contributor(self):
        viewer = User.objects.create_user('viewer', 'v@test.com', 'pass')
        _bind_user_to_config(viewer, self.config, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.post(self.url, {'content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)

    def test_add_empty_comment_ignored(self):
        resp = self.client.post(self.url, {'content': '   '}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Comment.objects.filter(object_id=self.config.pk, is_removed=False).count(), 0)


class ConfigCommentDeleteViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('author', 'a@test.com', 'pass')
        self.other = User.objects.create_user('other', 'o@test.com', 'pass')
        self.admin_user = User.objects.create_user('adm', 'adm@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        _bind_user_to_config(self.author, self.config, 'Contributor')
        _bind_user_to_config(self.other, self.config, 'Contributor')
        _bind_user_to_config(self.admin_user, self.config, 'Admin')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.comment = Comment.objects.create(
            content='original', user=self.author,
            content_type=ct, object_id=self.config.pk
        )
        self.url = reverse('config_comment_delete', kwargs={'comment_pk': self.comment.pk})

    def test_author_can_delete(self):
        self.client.force_login(self.author)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_admin_can_delete(self):
        self.client.force_login(self.admin_user)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_other_contributor_cannot_delete(self):
        self.client.force_login(self.other)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertFalse(self.comment.is_removed)

    def test_delete_requires_htmx(self):
        self.client.force_login(self.author)
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 400)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: errors — URLs not found, views don't exist yet.

- [ ] **Step 3: Add URL patterns to `pipes/config/urls.py`**

```python
# Add to imports at top:
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
    ConfigRecordUpdateView,
    ConfigCommentAddView,
    ConfigCommentDeleteView,
)

# Add to urlpatterns (before apipatterns):
path('configs/<int:pk>/comments/add/', ConfigCommentAddView.as_view(), name='config_comment_add'),
path('configs/comments/<int:comment_pk>/delete/', ConfigCommentDeleteView.as_view(), name='config_comment_delete'),
```

- [ ] **Step 4: Create `pipes/config/views/ConfigCommentAddView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord


def _comments_context(record, user):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    comments = Comment.objects.filter(
        content_type=ct, object_id=record.pk, is_removed=False
    ).select_related('user').order_by('-created_at')
    is_admin = user.is_superuser or user_has_role_on_object(user, record, min_level=4)
    return {'record': record, 'comments': comments, 'is_admin': is_admin}


class ConfigCommentAddView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=2):
            return HttpResponseForbidden()
        content = request.POST.get('content', '').strip()
        if content:
            ct = ContentType.objects.get_for_model(ConfigRecord)
            Comment.objects.create(
                content=content,
                user=request.user,
                content_type=ct,
                object_id=record.pk,
            )
        ctx = _comments_context(record, request.user)
        return render(request, 'partials/_comments_panel.html', ctx)
```

- [ ] **Step 5: Create `pipes/config/views/ConfigCommentDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigCommentAddView import _comments_context


class ConfigCommentDeleteView(LoginRequiredMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        comment = get_object_or_404(Comment, pk=comment_pk, is_removed=False)
        record = get_object_or_404(ConfigRecord, pk=comment.object_id)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=4)
        if comment.user != request.user and not is_admin:
            return HttpResponseForbidden()
        comment.is_removed = True
        comment.save(update_fields=['is_removed'])
        ctx = _comments_context(record, request.user)
        return render(request, 'partials/_comments_panel.html', ctx)
```

- [ ] **Step 6: Register new views in `pipes/config/views/__init__.py`**

```python
from .ConfigRecordAccessGroupAddView import ConfigRecordAccessGroupAddView
from .ConfigRecordAccessGroupRevokeView import ConfigRecordAccessGroupRevokeView
from .ConfigRecordCreateView import ConfigRecordCreateView
from .ConfigRecordDeleteView import ConfigRecordDeleteView
from .ConfigRecordListView import ConfigRecordListView
from .ConfigRecordUpdateView import ConfigRecordUpdateView
from .ConfigCommentAddView import ConfigCommentAddView
from .ConfigCommentDeleteView import ConfigCommentDeleteView
```

- [ ] **Step 7: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: all 8 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/config/views/ConfigCommentAddView.py pipes/config/views/ConfigCommentDeleteView.py pipes/config/views/__init__.py pipes/config/urls.py pipes/config/tests/test_comment_views.py
git commit -m "add comment add/delete views and URL patterns for config records"
```

---

## Task 2: Comments Partial Template + Update View Context

**Files:**
- Create: `pipes/config/templates/partials/_comments_panel.html`
- Modify: `pipes/config/views/ConfigRecordUpdateView.py` (GET method only — add `comments` to context)

**Interfaces:**
- Consumes: `_comments_context()` from Task 1 (returns `record`, `comments`, `is_admin`)
- Produces: `partials/_comments_panel.html` — a self-contained `<div id="comments-panel">` that the update template will `{% include %}` and HTMX will `outerHTML`-swap

---

- [ ] **Step 1: Create `pipes/config/templates/partials/_comments_panel.html`**

```html
<div id="comments-panel">
  <div class="d-flex justify-content-between align-items-center mb-2">
    <h6 class="fw-semibold mb-0"><i class="fa-regular fa-comment me-2"></i>Comments</h6>
    <span class="badge bg-secondary" style="font-size:0.65rem;">{{ comments|length }}</span>
  </div>
  <p class="text-muted small mb-3">Leave notes for collaborators on this configuration.</p>

  {% if comments %}
  <div class="mb-3" style="max-height:360px; overflow-y:auto;">
    {% for comment in comments %}
    <div class="d-flex gap-2 mb-3">
      <div class="flex-shrink-0 rounded-circle bg-secondary d-flex align-items-center justify-content-center"
           style="width:28px;height:28px;font-size:0.7rem;color:#fff;font-weight:600;">
        {{ comment.user.first_name|first|upper }}{{ comment.user.last_name|first|upper }}
      </div>
      <div class="flex-grow-1" style="min-width:0;">
        <div class="d-flex justify-content-between align-items-start">
          <span class="fw-semibold small">{{ comment.user.get_full_name|default:comment.user.email }}</span>
          <span class="text-muted" style="font-size:0.7rem; white-space:nowrap; margin-left:0.5rem;">
            {{ comment.created_at|date:"M j, Y g:i A" }}
          </span>
        </div>
        <div class="small mt-1" style="word-break:break-word;">{{ comment.content }}</div>
        {% if comment.user == request.user or is_admin %}
        <form hx-post="{% url 'config_comment_delete' comment.pk %}"
              hx-target="#comments-panel"
              hx-swap="outerHTML"
              class="d-inline">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm p-0 text-danger mt-1"
                  style="font-size:0.7rem; text-decoration:none;"
                  onclick="return confirm('Delete this comment?')">
            <i class="fa-solid fa-trash fa-xs me-1"></i>Delete
          </button>
        </form>
        {% endif %}
      </div>
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="text-muted small mb-3">No comments yet.</p>
  {% endif %}

  <form hx-post="{% url 'config_comment_add' record.pk %}"
        hx-target="#comments-panel"
        hx-swap="outerHTML"
        hx-on::after-request="this.querySelector('textarea').value=''"
        class="mt-2">
    {% csrf_token %}
    <textarea name="content" class="form-control mb-2"
              rows="3" placeholder="Add a comment…"
              style="font-size:0.82rem; resize:vertical;"></textarea>
    <button type="submit" class="btn btn-sm btn-outline-primary" style="font-size:0.8rem;">
      <i class="fa-solid fa-paper-plane me-1 fa-sm"></i>Post Comment
    </button>
  </form>
</div>
```

- [ ] **Step 2: Add `comments` to `ConfigRecordUpdateView.get()` context**

In `pipes/config/views/ConfigRecordUpdateView.py`, add these two imports at the top:

```python
from django.contrib.contenttypes.models import ContentType
from pipes.comments.models import Comment
```

Then in `ConfigRecordUpdateView.get()`, just before the `return render(...)` line, add:

```python
ct = ContentType.objects.get_for_model(ConfigRecord)
ctx['comments'] = Comment.objects.filter(
    content_type=ct, object_id=record.pk, is_removed=False
).select_related('user').order_by('-created_at')
```

The existing `collaborators_context()` call already puts `is_admin` into `ctx`, so the comments partial has everything it needs.

- [ ] **Step 3: Verify template renders without error**

Visit `http://127.0.0.1:8000/myproject/configs/<any-pk>/` in a browser. The page should load with no template errors. The right column will be wired in Task 3.

- [ ] **Step 4: Commit**

```bash
git add pipes/config/templates/partials/_comments_panel.html pipes/config/views/ConfigRecordUpdateView.py
git commit -m "add comments partial template and wire comments queryset into update view context"
```

---

## Task 3: Edit/Update Page Layout Refactor

**Files:**
- Modify: `pipes/config/templates/config-record-update.html`
- Modify: `pipes/config/static/css/configs.css`

**Interfaces:**
- Consumes: `comments` and `is_admin` from update view context (Task 2); `_comments_panel.html` partial (Task 2); `config_comment_add` / `config_comment_delete` URL names (Task 1)

---

- [ ] **Step 1: Replace the two-column grid in `config-record-update.html`**

The current grid is `col-lg-4` (left — upload, format, name, buttons, collaborators) + `col-lg-8` (right — editor).

Replace the entire `<div class="row g-4">…</div>` form body (lines 168–300, inside `<form>`) with the new layout below. Keep everything outside the row (context panel, error alert, the `<form>` tag itself, delete modal, collaborators modal) unchanged.

New row content inside the `<form>`:

```html
<div class="row g-4">

  <!-- Left column: name+format row, editor, action buttons -->
  <div class="col-lg-8">

    <!-- Name + Format in one row -->
    <div class="d-flex align-items-end gap-3 mb-3">
      <div class="flex-grow-1">
        <label for="id_name" class="form-label fw-medium small">Name <span class="text-danger">*</span></label>
        <input type="text" class="form-control" id="id_name" name="name"
               value="{{ name|default:'' }}" placeholder="e.g. Solar Integration Study" required
               {% if record.status == 'SUBMITTED' %}disabled{% endif %}>
      </div>
      <div class="flex-shrink-0 pb-1">
        <label class="form-label fw-medium small d-block">Format <span class="text-danger">*</span></label>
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
    </div>

    <!-- Editor -->
    <textarea id="id_content" name="content" class="form-control" style="display:none;">{{ content|default:'' }}</textarea>
    <div id="codemirror-editor"></div>
    <div class="form-text mt-1">Paste your config here, or replace it by uploading a file below.</div>

    <!-- Action buttons below editor -->
    <div class="d-flex align-items-center gap-2 mt-3 flex-wrap">
      <div class="col-6">
        <button type="submit" name="action" value="save" class="action-tile w-100"
                {% if record.status == 'SUBMITTED' %}disabled{% endif %}>
          <i class="fa-solid fa-floppy-disk action-tile-icon"></i>
          <span class="action-tile-label">Validate &amp; Save</span>
        </button>
        <div class="action-tile-help">Save and validate configuration data</div>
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
          {% if context_kind == 'catalog_model' or context_kind == 'catalog_dataset' %}
          <span class="action-tile-label">Submit to Catalog</span>
          {% elif context_kind == 'project_run' %}
          <span class="action-tile-label">Submit &amp; Add {{ kind_labels.project_run|default:"Project Runs" }}</span>
          {% else %}
          <span class="action-tile-label">Submit &amp; Create {{ kind_labels_singular.project|default:"Project" }}</span>
          {% endif %}
        </button>
        {% if context_kind == 'catalog_model' or context_kind == 'catalog_dataset' %}
        <div class="action-tile-help">Validate and publish this config to the catalog</div>
        {% elif context_kind == 'project_run' %}
        <div class="action-tile-help">Submit and add {{ kind_labels.project_run|default:"Project Runs" }}</div>
        {% else %}
        <div class="action-tile-help">Submit and create a new {{ kind_labels_singular.project|default:"project" }}</div>
        {% endif %}
      </div>
    </div>

    <!-- Upload file (secondary) -->
    <div class="mt-3">
      <input type="file" class="d-none" id="id_config_file" name="config_file" accept=".toml,.json,.yaml,.yml">
      <button type="button" class="btn btn-sm btn-outline-secondary" id="file-upload-btn"
              onclick="document.getElementById('id_config_file').click()"
              {% if record.status == 'SUBMITTED' %}disabled{% endif %}>
        <i class="fa-solid fa-arrow-up-from-bracket me-1 fa-sm"></i>
        <span id="file-upload-label">Replace with file&hellip;</span>
      </button>
      <span class="form-text ms-1">TOML, JSON, or YAML — replaces editor content.</span>
    </div>

  </div>

  <!-- Right column: collaborators + comments -->
  <div class="col-lg-4">

    <!-- Collaborators card -->
    <div class="card mb-3" style="font-size:0.82rem;">
      <div class="card-header d-flex justify-content-between align-items-center py-2">
        <span class="fw-semibold"><i class="fa-solid fa-users me-2"></i>Collaborators</span>
        {% if is_admin %}
        <button class="btn btn-sm btn-outline-secondary py-0 px-2" style="font-size:0.75rem;"
                data-bs-toggle="modal" data-bs-target="#collaboratorsModal">
          <i class="fa-solid fa-users fa-sm me-1"></i>Access
        </button>
        {% endif %}
      </div>
      <div class="card-body py-2">
        <p class="text-muted small mb-2">People granted access to view or edit this config.</p>
        {% if collaborator_rows %}
        <div class="table-responsive">
          <table class="table table-sm k-table mb-0" style="font-size:0.78rem;">
            <thead>
              <tr>
                <th>Email</th>
                <th>Group</th>
                <th>Role</th>
              </tr>
            </thead>
            <tbody>
              {% for row in collaborator_rows %}
              <tr>
                <td style="word-break:break-all;">{{ row.user.email }}</td>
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
    </div>

    <!-- Comments card -->
    <div class="card">
      <div class="card-body py-3 px-3">
        {% include "partials/_comments_panel.html" %}
      </div>
    </div>

  </div>

</div>
```

- [ ] **Step 2: Verify the page loads and layout looks correct**

Visit `http://127.0.0.1:8000/myproject/configs/<any-pk>/` — confirm:
- Name and Format appear side-by-side on one row
- Editor fills the left column
- Save/Submit buttons are below the editor
- Collaborators card appears in the right column
- Comments panel appears below collaborators
- Posting a comment via HTMX updates the panel without page reload
- The old `{% block right_sidebar %}{% endblock right_sidebar %}` override at the bottom of the template stays in place

- [ ] **Step 3: Commit**

```bash
git add pipes/config/templates/config-record-update.html
git commit -m "refactor config edit page to two-column layout with comments and collaborators on right"
```

---

## Task 4: Create Page Layout Refactor + Input Method Modal

**Files:**
- Modify: `pipes/config/templates/config-record-create.html`
- Modify: `pipes/config/static/css/configs.css`

---

- [ ] **Step 1: Add CSS for editor overlay and modal method cards to `configs.css`**

Append to `pipes/config/static/css/configs.css`:

```css
/* Input method modal cards */
.method-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 28px 20px;
  border: 2px solid #dee2e6;
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
  background: #fff;
  text-align: center;
  min-width: 140px;
}

.method-card:hover {
  border-color: #0079C2;
  background: #f0f7ff;
}

.method-card-icon {
  font-size: 2rem;
  color: #0079C2;
}

.method-card-label {
  font-size: 0.875rem;
  font-weight: 600;
  color: #212529;
}

/* Editor overlay — covers the editor until a method is chosen */
#editor-overlay {
  position: absolute;
  inset: 0;
  background: rgba(248, 249, 250, 0.85);
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 0.375rem;
  pointer-events: all;
  cursor: not-allowed;
}

#editor-wrapper {
  position: relative;
}
```

- [ ] **Step 2: Replace the full content of `config-record-create.html`**

Replace the file entirely with:

```html
{% extends "base.html" %}
{% load static config_tags %}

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

  <!-- Input method modal: static backdrop, cannot dismiss without choosing -->
  <div class="modal fade" id="inputMethodModal" tabindex="-1"
       data-bs-backdrop="static" data-bs-keyboard="false"
       aria-labelledby="inputMethodModalLabel" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content">
        <div class="modal-header border-0 pb-0">
          <h6 class="modal-title fw-semibold" id="inputMethodModalLabel">
            <i class="fa-solid fa-file-code me-2" style="color:#0079C2;"></i>How would you like to create this config?
          </h6>
        </div>
        <div class="modal-body pt-3 pb-4">
          <div class="d-flex gap-3 justify-content-center">
            <div class="method-card" id="method-upload" role="button" tabindex="0">
              <i class="fa-solid fa-arrow-up-from-bracket method-card-icon"></i>
              <span class="method-card-label">Upload File</span>
              <span class="text-muted" style="font-size:0.75rem;">TOML, JSON, or YAML</span>
            </div>
            <div class="method-card" id="method-manual" role="button" tabindex="0">
              <i class="fa-solid fa-keyboard method-card-icon"></i>
              <span class="method-card-label">Manual Input</span>
              <span class="text-muted" style="font-size:0.75rem;">Type directly in editor</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">New Config</h4>
      <p class="text-muted small mb-0">Create a TOML, JSON, or YAML configuration record.</p>
    </div>
    <a href="{% url 'project_list' %}" class="btn btn-sm btn-outline-secondary">
      <i class="fa-solid fa-xmark me-1"></i>Cancel
    </a>
  </div>

  <div class="mb-4" style="background:#f8f9fa; padding-bottom:1rem;">
    <div class="px-3 py-2 d-flex align-items-center gap-2">
      <i class="fa-solid fa-circle-info" style="color:#0079C2; font-size:0.85rem;"></i>
      {% if context_kind == 'catalog_model' %}
      <span class="fw-semibold text-dark" style="font-size:0.82rem;">Config for Model Catalog</span>
      {% elif context_kind == 'catalog_dataset' %}
      <span class="fw-semibold text-dark" style="font-size:0.82rem;">Config for Dataset Catalog</span>
      {% elif anchor_entity and context_kind %}
      <span class="fw-semibold text-dark" style="font-size:0.82rem;">Config Context for {{ context_kind|kind_label:kind_labels }}</span>
      {% else %}
      <span class="fw-semibold text-dark" style="font-size:0.82rem;">Config Context for {{ kind_labels_singular.project|default:"Project" }}</span>
      {% endif %}
    </div>
    <div class="px-3 pb-2">
      {% if context_kind == 'catalog_model' %}
      <p class="text-muted small mb-0 py-1">This config will submit one or more catalog models to the catalog. No project context is needed — catalog entries are standalone.</p>
      {% elif context_kind == 'catalog_dataset' %}
      <p class="text-muted small mb-0 py-1">This config will submit one or more catalog datasets to the catalog. No project context is needed — catalog entries are standalone.</p>
      {% elif anchor_entity and context_kind %}
      <dl class="mb-0 row g-0" style="font-size:0.82rem;">
        {% for a in anchor_ancestors %}
        <dt class="col-4 text-muted fw-normal py-1">{{ a.kind|kind_label:kind_labels_singular }}</dt>
        <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ a.current_version.metadata.name|default:a.name }}</dd>
        {% endfor %}
        <dt class="col-4 fw-semibold py-1" style="color:#0079C2;">{{ anchor_entity.kind|kind_label:kind_labels_singular }}</dt>
        <dd class="col-8 fw-bold mb-0 py-1 ps-3" style="color:#0079C2;">{{ anchor_entity.current_version.metadata.name|default:anchor_entity.name }}</dd>
      </dl>
      {% else %}
      <p class="text-muted small mb-0 py-1">This config will create a new {{ kind_labels_singular.project|default:"project" }} and its entities. No parent context — this is a top-level config.</p>
      {% endif %}
    </div>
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
    {% if anchor_entity %}
    <input type="hidden" name="anchor_pk" value="{{ anchor_entity.pk }}">
    {% endif %}
    {% if context_kind %}
    <input type="hidden" name="context_kind" value="{{ context_kind }}">
    {% endif %}

    <!-- Hidden file input — triggered programmatically -->
    <input type="file" class="d-none" id="id_config_file" name="config_file"
           accept=".toml,.json,.yaml,.yml">

    <div class="row g-4">

      <!-- Left column: name+format row, editor, buttons -->
      <div class="col-lg-8">

        <!-- Name + Format in one row -->
        <div class="d-flex align-items-end gap-3 mb-3">
          <div class="flex-grow-1">
            <label for="id_name" class="form-label fw-medium small">Name <span class="text-danger">*</span></label>
            <input type="text" class="form-control" id="id_name" name="name"
                   value="{{ name|default:'' }}" placeholder="e.g. Solar Integration Study" required>
          </div>
          <div class="flex-shrink-0 pb-1">
            <label class="form-label fw-medium small d-block">Format <span class="text-danger">*</span></label>
            <div class="d-flex gap-2">
              <input type="radio" class="fmt-radio" name="format" id="fmt_toml" value="TOML" {% if fmt == 'TOML' %}checked{% endif %} autocomplete="off">
              <label class="fmt-tile" for="fmt_toml"><i class="fa-solid fa-check fmt-check"></i>TOML</label>
              <input type="radio" class="fmt-radio" name="format" id="fmt_json" value="JSON" {% if fmt == 'JSON' %}checked{% endif %} autocomplete="off">
              <label class="fmt-tile" for="fmt_json"><i class="fa-solid fa-check fmt-check"></i>JSON</label>
              <input type="radio" class="fmt-radio" name="format" id="fmt_yaml" value="YAML" {% if fmt == 'YAML' %}checked{% endif %} autocomplete="off">
              <label class="fmt-tile" for="fmt_yaml"><i class="fa-solid fa-check fmt-check"></i>YAML</label>
            </div>
          </div>
        </div>

        <!-- Editor with overlay -->
        <div id="editor-wrapper">
          <div id="editor-overlay">
            <span class="text-muted small"><i class="fa-solid fa-lock me-1"></i>Choose an input method above</span>
          </div>
          <textarea id="id_content" name="content" class="form-control" style="display:none;">{{ content|default:'' }}</textarea>
          <div id="codemirror-editor"></div>
        </div>
        <div class="form-text mt-1">Paste your config here, or upload a file.</div>

        <!-- Action buttons -->
        <div class="d-flex align-items-start gap-3 mt-3">
          <div>
            <button type="submit" class="action-tile">
              <i class="fa-solid fa-floppy-disk action-tile-icon"></i>
              <span class="action-tile-label">Save Config</span>
            </button>
            <div class="action-tile-help">Save a new configuration record</div>
          </div>
        </div>

      </div>

      <!-- Right column: empty on create (no record pk yet) -->
      <div class="col-lg-4">
        <div class="card text-center py-5" style="border-style:dashed; color:#adb5bd;">
          <i class="fa-regular fa-comment fa-2x mb-2"></i>
          <p class="small mb-0">Comments available after saving</p>
        </div>
      </div>

    </div>
  </form>

</div>
{% endblock content %}


{% block extra_scripts %}
  <script src="{% static 'vendor/codemirror/6.65.7/js/codemirror.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.toml.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.javascript.min.js' %}"></script>
  <script src="{% static 'vendor/codemirror/6.65.7/js/mode.yaml.min.js' %}"></script>
  <script>
    const textarea = document.getElementById('id_content');
    const modeMap = { TOML: 'toml', JSON: 'application/json', YAML: 'yaml' };
    const overlay = document.getElementById('editor-overlay');
    const fileInput = document.getElementById('id_config_file');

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
      readOnly: true,
    });

    function fitEditorToFooter() {
      const cmEl = document.querySelector('#codemirror-editor .CodeMirror');
      const footer = document.querySelector('footer');
      if (!cmEl || !footer) return;
      const top = cmEl.getBoundingClientRect().top + window.scrollY;
      const footerTop = footer.getBoundingClientRect().top + window.scrollY;
      const height = Math.max(200, footerTop - top - 120);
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

    function unlockEditor() {
      overlay.style.display = 'none';
      editor.setOption('readOnly', false);
      editor.focus();
    }

    function showMethodModal() {
      bootstrap.Modal.getInstance(document.getElementById('inputMethodModal')).show();
    }

    // Manual input: unlock editor directly
    document.getElementById('method-manual').addEventListener('click', function() {
      bootstrap.Modal.getInstance(document.getElementById('inputMethodModal')).hide();
      document.getElementById('inputMethodModal').addEventListener('hidden.bs.modal', unlockEditor, { once: true });
    });

    // Upload file: close modal, open file picker; reopen modal if cancelled
    document.getElementById('method-upload').addEventListener('click', function() {
      bootstrap.Modal.getInstance(document.getElementById('inputMethodModal')).hide();
      document.getElementById('inputMethodModal').addEventListener('hidden.bs.modal', function() {
        fileInput.click();
      }, { once: true });
    });

    fileInput.addEventListener('change', function() {
      if (!this.files || !this.files[0]) {
        // User cancelled — reopen modal
        showMethodModal();
        return;
      }
      const file = this.files[0];
      const ext = file.name.split('.').pop().toLowerCase();
      const extMap = { toml: 'TOML', json: 'JSON', yaml: 'YAML', yml: 'YAML' };
      if (extMap[ext]) {
        const radio = document.querySelector(`input[name="format"][value="${extMap[ext]}"]`);
        if (radio) radio.checked = true;
        editor.setOption('mode', modeMap[extMap[ext]] || 'toml');
      }
      const nameInput = document.getElementById('id_name');
      if (!nameInput.value) {
        nameInput.value = file.name.replace(/\.[^/.]+$/, '');
      }
      const reader = new FileReader();
      reader.onload = function(e) {
        unlockEditor();
        editor.setValue(e.target.result);
        editor.setOption('mode', modeMap[getSelectedFormat()] || 'toml');
      };
      reader.readAsText(file);
    });

    // Show modal on page load
    const methodModal = new bootstrap.Modal(document.getElementById('inputMethodModal'));
    methodModal.show();
  </script>
{% endblock extra_scripts %}
```

- [ ] **Step 3: Verify the create page flow**

Visit `http://127.0.0.1:8000/myproject/configs/create/?kind=project` and confirm:
1. Modal appears immediately; editor is locked with overlay
2. Clicking "Upload File" → modal closes → file picker opens
3. Cancelling file picker → modal reopens
4. Selecting a file → modal stays closed, editor unlocks, content populated, format auto-selected
5. Clicking "Manual Input" → modal closes, editor unlocks
6. Name + Format tiles appear in the same row above the editor
7. Save button is below the editor
8. Right column shows the "Comments available after saving" placeholder card

- [ ] **Step 4: Commit**

```bash
git add pipes/config/templates/config-record-create.html pipes/config/static/css/configs.css
git commit -m "refactor config create page with input method modal and two-column layout"
```

---

## Self-Review Checklist

- [x] **Spec coverage:**
  - Input method modal (create, static backdrop, upload/manual) → Task 4 ✓
  - Name + Format in same row → Tasks 3 and 4 ✓
  - Editor moved to left (col-lg-8) → Tasks 3 and 4 ✓
  - Save/action buttons below editor → Tasks 3 and 4 ✓
  - Right column: Collaborators on top, Comments below (update page) → Task 3 ✓
  - Comments HTMX add/delete → Tasks 1 and 2 ✓
  - Plain textarea for comment input → Task 2 ✓
  - Comments only on update page → Tasks 2 and 4 ✓
  - Upload file triggers file picker immediately, cancelling reopens modal → Task 4 ✓

- [x] **No placeholders:** All code blocks are complete.

- [x] **Type consistency:** `_comments_context()` defined in `ConfigCommentAddView.py`, imported by `ConfigCommentDeleteView.py` — name used consistently in both tasks.
