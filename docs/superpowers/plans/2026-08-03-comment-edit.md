# Comment Edit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add author-only inline comment editing to both the config-record and catalog surfaces, built on a shared extraction of the currently-duplicated comment machinery into `pipes/comments/`.

**Architecture:** A `CommentPanelMixin` in `pipes/comments/views.py` owns the HTMX guard, role resolution, queryset, and whole-panel re-render; three base view classes (Add, Edit, Delete) extend it; each app subclasses with declarative attributes. One shared template pair, one `comments.js`, and one `comments.css` replace the four duplicated copies. The `ConfigRecordUpdateView` page GET is also switched to use the shared context builder so the `can_edit` annotation is present on first load.

**Tech Stack:** Django 6, HTMX (whole-panel `outerHTML` swap), Bootstrap 5 dropdowns/modals, vanilla JS (no Alpine needed for the toggle), existing `user_has_role_on_object` access helper.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`
- Never use `|safe` on `comment.content` in any template — stored XSS risk documented in the existing code.
- `comment.content` max 2000 characters — enforced in views, not the model.
- All comment views require `HX-Request` header; return `HttpResponseBadRequest()` (400) if absent.
- Whole-panel HTMX swap: every comment response renders the full panel partial, targeting `#comments-panel` (config) or `#catalog-comments-panel` (catalog). Never narrow the swap target — the `htmx:afterSettle` height-sync listener at `config-record-update.html:425` depends on the `comments-panel` id.
- `editing_pk` in context must be an `int`, not a string — Django template `==` comparison is type-sensitive.
- Tests run inside Docker. No `.venv` or `pyenv` environments.
- Delete permissions are intentionally left unchanged (backend: author-or-admin; template: superuser only).

---

## File Map

**Created:**
- `pipes/comments/views.py` — `CommentPanelMixin`, `CommentAddBaseView`, `CommentEditBaseView`, `CommentDeleteBaseView`
- `pipes/comments/templates/comments/_panel.html` — shared panel (header, loop, post form, delete modal)
- `pipes/comments/static/css/comments.css` — comment styles extracted from both app stylesheets + new edit styles
- `pipes/comments/static/js/comments.js` — `initComments()`, `renderCommentBodies()`, quote-reply, delete modal, edit toggle
- `pipes/comments/tests/test_comment_edit.py` — cross-surface edit tests including IDOR regression
- `pipes/catalog/tests/test_catalog_comment_views.py` — catalog add/edit/delete tests (zero coverage today)
- `pipes/comments/migrations/0002_comment_updated_at.py` — adds `updated_at` nullable field

**Modified:**
- `pipes/comments/models.py` — add `updated_at` field
- `pipes/comments/admin.py` — add `updated_at` to display/readonly
- `pipes/config/views/ConfigCommentAddView.py` — shrink to subclass; `_comments_context` wrapper stays
- `pipes/config/views/ConfigCommentDeleteView.py` — shrink to subclass
- `pipes/config/views/__init__.py` — add `ConfigCommentEditView`
- `pipes/config/urls.py` — add `config_comment_edit` URL
- `pipes/catalog/views/CatalogCommentAddView.py` — shrink to subclass; `_catalog_comments_context` wrapper stays
- `pipes/catalog/views/CatalogCommentDeleteView.py` — shrink to subclass
- `pipes/catalog/views/__init__.py` — add `CatalogCommentEditView`
- `pipes/catalog/urls.py` — add `catalog_comment_edit` URL
- `pipes/config/views/ConfigRecordUpdateView.py:173-176` — use `_comments_context()` instead of inline queryset
- `pipes/config/templates/config-record-update.html:320` — include `comments/_panel.html` with context
- `pipes/config/templates/config-record-update.html:425` — update `htmx:afterSettle` id check if needed
- `pipes/catalog/templates/catalog-detail.html:428` — include `comments/_panel.html` with context
- `pipes/config/static/css/configs.css:156-232` — remove comment rules (keep editor popup rules from 234+)
- `pipes/catalog/static/css/catalog.css:390-472` — remove comment rules

**Deleted:**
- `pipes/config/templates/partials/_comments_panel.html`
- `pipes/catalog/templates/partials/_catalog_comments_panel.html`

**New view files to create:**
- `pipes/config/views/ConfigCommentEditView.py`
- `pipes/catalog/views/CatalogCommentEditView.py`

---

## Task 1: Fix the red baseline test

Before any refactoring, get the test suite green. `test_comment_views.py` is currently failing because it POSTs `{'content': ...}` but the view reads `comment_content`.

**Files:**
- Modify: `pipes/config/tests/test_comment_views.py:32,37,44,48`

**Interfaces:**
- Produces: green baseline — all 8 existing tests pass

- [ ] **Step 1: Run tests to confirm the failure**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: `FAILED (failures=1)` — `test_add_comment_creates_record` fails with `AssertionError: 0 != 1`.

- [ ] **Step 2: Fix the payload key in all four POST calls**

In `pipes/config/tests/test_comment_views.py`, change every `{'content': ...}` to `{'comment_content': ...}`:

Line 32: `resp = self.client.post(self.url, {'comment_content': 'hello world'}, HTTP_HX_REQUEST='true')`
Line 37: `resp = self.client.post(self.url, {'comment_content': 'hello'})`
Line 44: `resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')`
Line 48: `resp = self.client.post(self.url, {'comment_content': '   '}, HTTP_HX_REQUEST='true')`

- [ ] **Step 3: Run tests to confirm green**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: `Ran 8 tests — OK`.

- [ ] **Step 4: Commit**

```bash
git add pipes/config/tests/test_comment_views.py
git commit -m "fix: correct comment_content payload key in test_comment_views"
```

---

## Task 2: Add `updated_at` to the Comment model

**Files:**
- Modify: `pipes/comments/models.py`
- Modify: `pipes/comments/admin.py`
- Create: `pipes/comments/migrations/0002_comment_updated_at.py`

**Interfaces:**
- Produces: `Comment.updated_at` — `DateTimeField`, `null=True`, `blank=True`; `NULL` means never edited.

- [ ] **Step 1: Add the field to the model**

Edit `pipes/comments/models.py`. The full file after the change:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone


class Comment(models.Model):
    content = models.TextField(verbose_name='Content')
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(verbose_name='Created At', default=timezone.now)
    updated_at = models.DateTimeField(verbose_name='Updated At', null=True, blank=True)
    is_removed = models.BooleanField(verbose_name='Is Removed', default=False)

    content_type = models.ForeignKey(ContentType, verbose_name='content type', on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField(verbose_name='Object Id', db_index=True)
    content_object = GenericForeignKey(ct_field='content_type', fk_field='object_id')

    class Meta:
        verbose_name = 'Comment'
        verbose_name_plural = 'Comments'
        ordering = ('-created_at',)
        db_table = 'pipes_comments'
```

- [ ] **Step 2: Generate the migration**

```bash
docker compose exec app python manage.py makemigrations comments --name comment_updated_at --settings pipes.settings.local
```

Expected: creates `pipes/comments/migrations/0002_comment_updated_at.py`.

- [ ] **Step 3: Verify the migration content looks right**

```bash
cat pipes/comments/migrations/0002_comment_updated_at.py
```

Expected: `AddField` for `updated_at`, `null=True`, `blank=True`, dependency on `0001_initial`.

- [ ] **Step 4: Run the migration**

```bash
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

- [ ] **Step 5: Update admin**

Edit `pipes/comments/admin.py`. Full file after change:

```python
from django.contrib import admin

from pipes.comments.models import Comment


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ['content_object', 'user', 'content', 'created_at', 'updated_at', 'is_removed']
    readonly_fields = ['content_type', 'object_id', 'created_at', 'updated_at', 'user', 'content', 'content_object']
```

- [ ] **Step 6: Run existing tests to make sure migration didn't break anything**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: `Ran 8 tests — OK`.

- [ ] **Step 7: Commit**

```bash
git add pipes/comments/models.py pipes/comments/admin.py pipes/comments/migrations/0002_comment_updated_at.py
git commit -m "feat: add updated_at to Comment model for edit tracking"
```

---

## Task 3: Build the shared view layer in `pipes/comments/views.py`

This is the core extraction. The mixin owns all shared logic; base views extend it; the IDOR fix (content-type check) lives here.

**Files:**
- Create: `pipes/comments/views.py`

**Interfaces:**
- Produces:
  - `CommentPanelMixin` — abstract base with `model`, `template_name`, `panel_id`, `context_object_name` class attrs; methods: `get_target(request, pk) -> model instance`, `get_extra_context() -> dict`, `build_panel_context(request, target) -> dict`, `render_panel(request, target, extra=None) -> HttpResponse`
  - `CommentAddBaseView(LoginRequiredMixin, CommentPanelMixin, View)` — `post(request, pk)`
  - `CommentEditBaseView(LoginRequiredMixin, CommentPanelMixin, View)` — `post(request, comment_pk)`
  - `CommentDeleteBaseView(LoginRequiredMixin, CommentPanelMixin, View)` — `post(request, comment_pk)`

- [ ] **Step 1: Create `pipes/comments/views.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment


class CommentPanelMixin:
    model = None           # e.g. ConfigRecord
    template_name = None   # e.g. 'comments/_panel.html'
    panel_id = None        # e.g. 'comments-panel'
    context_object_name = None  # e.g. 'record'

    def get_target(self, request, pk):
        return get_object_or_404(self.model, pk=pk)

    def get_extra_context(self):
        return {}

    def build_panel_context(self, request, target):
        ct = ContentType.objects.get_for_model(self.model)
        comments = list(
            Comment.objects.filter(
                content_type=ct, object_id=target.pk, is_removed=False
            ).select_related('user').order_by('created_at')
        )
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=4)
        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=2)
        # Annotate can_edit per comment
        for comment in comments:
            comment.can_edit = (
                comment.user_id == request.user.id
                and is_contributor
            )
        ctx = {
            self.context_object_name: target,
            'comments': comments,
            'is_admin': is_admin,
            'is_contributor': is_contributor,
            'panel_id': self.panel_id,
        }
        ctx.update(self.get_extra_context())
        return ctx

    def render_panel(self, request, target, extra=None):
        ctx = self.build_panel_context(request, target)
        if extra:
            ctx.update(extra)
        return render(request, self.template_name, ctx)


class CommentAddBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        target = self.get_target(request, pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, target, min_level=2):
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if len(content) > 2000:
            return self.render_panel(request, target, {
                'comment_error': f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.',
                'comment_draft': content,
            })
        if content:
            ct = ContentType.objects.get_for_model(self.model)
            Comment.objects.create(
                content=content,
                user=request.user,
                content_type=ct,
                object_id=target.pk,
            )
        return self.render_panel(request, target)


class CommentEditBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        ct = ContentType.objects.get_for_model(self.model)
        comment = get_object_or_404(Comment, pk=comment_pk, content_type=ct, is_removed=False)
        # Resolve target via content_type-safe lookup
        target = self.get_target(request, comment.object_id)
        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=2)
        if comment.user_id != request.user.id or not is_contributor:
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if not content:
            return self.render_panel(request, target, {
                'comment_error': 'Comment cannot be empty.',
                'edit_draft': content,
                'editing_pk': int(comment_pk),
            })
        if len(content) > 2000:
            return self.render_panel(request, target, {
                'comment_error': f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.',
                'edit_draft': content,
                'editing_pk': int(comment_pk),
            })
        if content != comment.content:
            comment.content = content
            comment.updated_at = timezone.now()
            comment.save(update_fields=['content', 'updated_at'])
        return self.render_panel(request, target)


class CommentDeleteBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        ct = ContentType.objects.get_for_model(self.model)
        comment = get_object_or_404(Comment, pk=comment_pk, content_type=ct, is_removed=False)
        target = self.get_target(request, comment.object_id)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=4)
        if comment.user != request.user and not is_admin:
            return HttpResponseForbidden()
        comment.is_removed = True
        comment.save(update_fields=['is_removed'])
        return self.render_panel(request, target)
```

- [ ] **Step 2: Verify Python syntax**

```bash
docker compose exec app python -c "import pipes.comments.views; print('OK')" 2>&1
```

Expected: `OK`.

- [ ] **Step 3: Commit**

```bash
git add pipes/comments/views.py
git commit -m "feat: add shared CommentPanelMixin and base Add/Edit/Delete views"
```

---

## Task 4: Wire config app views to the shared base

Replace `ConfigCommentAddView` and `ConfigCommentDeleteView` with subclasses, and add `ConfigCommentEditView`. Keep the `_comments_context` helper as a thin wrapper (it's imported by `ConfigRecordUpdateView` and `ConfigCommentDeleteView`).

**Files:**
- Modify: `pipes/config/views/ConfigCommentAddView.py`
- Modify: `pipes/config/views/ConfigCommentDeleteView.py`
- Create: `pipes/config/views/ConfigCommentEditView.py`
- Modify: `pipes/config/views/__init__.py`
- Modify: `pipes/config/urls.py`

**Interfaces:**
- Consumes: `CommentAddBaseView`, `CommentEditBaseView`, `CommentDeleteBaseView` from `pipes.comments.views`
- Produces: `config_comment_edit` URL at `configs/comments/<int:comment_pk>/edit/`

- [ ] **Step 1: Rewrite `ConfigCommentAddView.py`**

Full file content:

```python
from django.contrib.contenttypes.models import ContentType

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.comments.views import CommentAddBaseView
from pipes.config.models import ConfigRecord


def _comments_context(record, user):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    comments = list(
        Comment.objects.filter(
            content_type=ct, object_id=record.pk, is_removed=False
        ).select_related('user').order_by('created_at')
    )
    is_admin = user.is_superuser or user_has_role_on_object(user, record, min_level=4)
    is_contributor = user.is_superuser or user_has_role_on_object(user, record, min_level=2)
    for comment in comments:
        comment.can_edit = comment.user_id == user.id and is_contributor
    return {
        'record': record,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'comments-panel',
    }


class ConfigCommentAddView(CommentAddBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
```

- [ ] **Step 2: Rewrite `ConfigCommentDeleteView.py`**

Full file content:

```python
from pipes.comments.views import CommentDeleteBaseView
from pipes.config.models import ConfigRecord


class ConfigCommentDeleteView(CommentDeleteBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
```

- [ ] **Step 3: Create `ConfigCommentEditView.py`**

Full file content:

```python
from pipes.comments.views import CommentEditBaseView
from pipes.config.models import ConfigRecord


class ConfigCommentEditView(CommentEditBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
```

- [ ] **Step 4: Export from `pipes/config/views/__init__.py`**

Add to the end of the file:

```python
from .ConfigCommentEditView import ConfigCommentEditView
```

- [ ] **Step 5: Register the URL in `pipes/config/urls.py`**

Add `ConfigCommentEditView` to the import block:

```python
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
    ConfigRecordUpdateView,
    ConfigCommentAddView,
    ConfigCommentDeleteView,
    ConfigCommentEditView,
)
```

Add to `urlpatterns` after the delete line:

```python
path('configs/comments/<int:comment_pk>/edit/', ConfigCommentEditView.as_view(), name='config_comment_edit'),
```

- [ ] **Step 6: Verify imports resolve**

```bash
docker compose exec app python -c "from pipes.config.views import ConfigCommentEditView; print('OK')" 2>&1
```

Expected: `OK`.

- [ ] **Step 7: Run existing config comment tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: `Ran 8 tests — OK`. (Tests still pass because `_comments_context` wrapper is intact and the add/delete logic is equivalent.)

- [ ] **Step 8: Commit**

```bash
git add pipes/config/views/ConfigCommentAddView.py pipes/config/views/ConfigCommentDeleteView.py pipes/config/views/ConfigCommentEditView.py pipes/config/views/__init__.py pipes/config/urls.py
git commit -m "feat: wire config comment views to shared base, add ConfigCommentEditView"
```

---

## Task 5: Wire catalog app views to the shared base

Same pattern as Task 4 for the catalog surface. The catalog `get_target` override filters through `get_visible_catalogs()`.

**Files:**
- Modify: `pipes/catalog/views/CatalogCommentAddView.py`
- Modify: `pipes/catalog/views/CatalogCommentDeleteView.py`
- Create: `pipes/catalog/views/CatalogCommentEditView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`

**Interfaces:**
- Consumes: `CommentAddBaseView`, `CommentEditBaseView`, `CommentDeleteBaseView`; `get_visible_catalogs` from `pipes.catalog.utils`
- Produces: `catalog_comment_edit` URL at `catalogs/comments/<int:comment_pk>/edit/`

- [ ] **Step 1: Rewrite `CatalogCommentAddView.py`**

Full file content:

```python
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_visible_catalogs
from pipes.comments.models import Comment
from pipes.comments.views import CommentAddBaseView


def _catalog_comments_context(catalog, user):
    ct = ContentType.objects.get_for_model(Catalog)
    comments = list(
        Comment.objects.filter(
            content_type=ct, object_id=catalog.pk, is_removed=False
        ).select_related('user').order_by('created_at')
    )
    is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=4)
    is_contributor = user.is_superuser or user_has_role_on_object(user, catalog, min_level=2)
    for comment in comments:
        comment.can_edit = comment.user_id == user.id and is_contributor
    return {
        'catalog': catalog,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'catalog-comments-panel',
    }


class CatalogCommentAddView(CommentAddBaseView):
    model = Catalog
    template_name = 'comments/_panel.html'
    panel_id = 'catalog-comments-panel'
    context_object_name = 'catalog'

    def get_target(self, request, pk):
        return get_object_or_404(get_visible_catalogs(request.user), pk=pk)
```

- [ ] **Step 2: Rewrite `CatalogCommentDeleteView.py`**

Full file content:

```python
from django.shortcuts import get_object_or_404

from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_visible_catalogs
from pipes.comments.views import CommentDeleteBaseView


class CatalogCommentDeleteView(CommentDeleteBaseView):
    model = Catalog
    template_name = 'comments/_panel.html'
    panel_id = 'catalog-comments-panel'
    context_object_name = 'catalog'

    def get_target(self, request, pk):
        return get_object_or_404(get_visible_catalogs(request.user), pk=pk)
```

- [ ] **Step 3: Create `CatalogCommentEditView.py`**

Full file content:

```python
from django.shortcuts import get_object_or_404

from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_visible_catalogs
from pipes.comments.views import CommentEditBaseView


class CatalogCommentEditView(CommentEditBaseView):
    model = Catalog
    template_name = 'comments/_panel.html'
    panel_id = 'catalog-comments-panel'
    context_object_name = 'catalog'

    def get_target(self, request, pk):
        return get_object_or_404(get_visible_catalogs(request.user), pk=pk)
```

- [ ] **Step 4: Export from `pipes/catalog/views/__init__.py`**

Add to the end of the file:

```python
from .CatalogCommentEditView import CatalogCommentEditView
```

- [ ] **Step 5: Register the URL in `pipes/catalog/urls.py`**

Add `CatalogCommentEditView` to the import block at the top:

```python
from .views import (
    ...existing imports...,
    CatalogCommentEditView,
)
```

Add to `urlpatterns` after the catalog comment delete line:

```python
path('catalogs/comments/<int:comment_pk>/edit/', CatalogCommentEditView.as_view(), name='catalog_comment_edit'),
```

- [ ] **Step 6: Verify imports resolve**

```bash
docker compose exec app python -c "from pipes.catalog.views import CatalogCommentEditView; print('OK')" 2>&1
```

Expected: `OK`.

- [ ] **Step 7: Run all existing comment tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: `Ran 8 tests — OK`.

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/views/CatalogCommentAddView.py pipes/catalog/views/CatalogCommentDeleteView.py pipes/catalog/views/CatalogCommentEditView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py
git commit -m "feat: wire catalog comment views to shared base, add CatalogCommentEditView"
```

---

## Task 6: Build the shared panel template

Create `pipes/comments/templates/comments/_panel.html`. This replaces both app partial templates. The old partials are deleted afterward and the two host templates updated to include the new one.

**Files:**
- Create: `pipes/comments/templates/comments/_panel.html`
- Modify: `pipes/config/templates/config-record-update.html:320`
- Modify: `pipes/catalog/templates/catalog-detail.html:428`
- Delete: `pipes/config/templates/partials/_comments_panel.html`
- Delete: `pipes/catalog/templates/partials/_catalog_comments_panel.html`
- Modify: `pipes/config/views/ConfigRecordUpdateView.py:173-176`

The `comments/_panel.html` is parameterised by context values supplied by the mixin: `panel_id`, `record` or `catalog` (whichever `context_object_name` is), `comments`, `is_admin`, `is_contributor`. URL tags use `{% url %}` built from `panel_id` — but the two surfaces have different URL name patterns, so the template needs the add/delete/edit URL names or prefixes passed in context. We pass three context variables: `add_url` (the full add URL), `delete_url_prefix` (e.g. `/configs/comments/`), `edit_url_prefix` (e.g. `/configs/comments/`). Add these to `build_panel_context` in the mixin and to the `_comments_context` / `_catalog_comments_context` wrappers.

**Interfaces:**
- Consumes: `panel_id`, `add_url`, `delete_url_prefix`, `edit_url_prefix`, `comments`, `is_admin`, `is_contributor`, `comment_error`, `comment_draft`, `editing_pk`, `edit_draft` from context
- Produces: template at `comments/_panel.html` included from both host templates

- [ ] **Step 1: Update `CommentPanelMixin.build_panel_context` to supply URL context**

Add three class attributes and populate them in `build_panel_context`. Edit `pipes/comments/views.py`:

Add to `CommentPanelMixin` class body (below `context_object_name = None`):

```python
    add_url_name = None        # e.g. 'config_comment_add' — requires pk arg
    delete_url_prefix = None   # e.g. '/configs/comments/'
    edit_url_prefix = None     # e.g. '/configs/comments/'
```

In `build_panel_context`, after setting `ctx`, resolve `add_url` from `add_url_name`:

```python
        from django.urls import reverse
        ctx['add_url'] = reverse(self.add_url_name, args=[target.pk]) if self.add_url_name else ''
        ctx['delete_url_prefix'] = self.delete_url_prefix or ''
        ctx['edit_url_prefix'] = self.edit_url_prefix or ''
```

- [ ] **Step 2: Update `ConfigCommentAddView` (and Edit/Delete) with URL attrs**

In `pipes/config/views/ConfigCommentAddView.py`, add to `ConfigCommentAddView`:

```python
    add_url_name = 'config_comment_add'
    delete_url_prefix = '/configs/comments/'
    edit_url_prefix = '/configs/comments/'
```

In `pipes/config/views/ConfigCommentDeleteView.py`, add the same three attributes to `ConfigCommentDeleteView`.

In `pipes/config/views/ConfigCommentEditView.py`, add the same three attributes to `ConfigCommentEditView`.

Also update `_comments_context` wrapper in `ConfigCommentAddView.py` to include these keys:

```python
def _comments_context(record, user):
    ...existing logic...
    ctx = {
        'record': record,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'comments-panel',
        'add_url': reverse('config_comment_add', args=[record.pk]),
        'delete_url_prefix': '/configs/comments/',
        'edit_url_prefix': '/configs/comments/',
    }
    return ctx
```

Add `from django.urls import reverse` at the top of `ConfigCommentAddView.py`.

- [ ] **Step 3: Update `CatalogCommentAddView` (and Edit/Delete) with URL attrs**

In `pipes/catalog/views/CatalogCommentAddView.py`, add to `CatalogCommentAddView`:

```python
    add_url_name = 'catalog_comment_add'
    delete_url_prefix = '/catalogs/comments/'
    edit_url_prefix = '/catalogs/comments/'
```

In `pipes/catalog/views/CatalogCommentDeleteView.py`, add the same three attributes.

In `pipes/catalog/views/CatalogCommentEditView.py`, add the same three attributes.

Also update `_catalog_comments_context` wrapper in `CatalogCommentAddView.py`:

```python
def _catalog_comments_context(catalog, user):
    ...existing logic...
    ctx = {
        'catalog': catalog,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'catalog-comments-panel',
        'add_url': reverse('catalog_comment_add', args=[catalog.pk]),
        'delete_url_prefix': '/catalogs/comments/',
        'edit_url_prefix': '/catalogs/comments/',
    }
    return ctx
```

Add `from django.urls import reverse` at the top of `CatalogCommentAddView.py`.

- [ ] **Step 4: Update `ConfigRecordUpdateView` to call `_comments_context`**

In `pipes/config/views/ConfigRecordUpdateView.py`, replace lines 173-176:

```python
        ct = ContentType.objects.get_for_model(ConfigRecord)
        ctx['comments'] = Comment.objects.filter(
            content_type=ct, object_id=record.pk, is_removed=False
        ).select_related('user').order_by('created_at')
```

with:

```python
        from pipes.config.views.ConfigCommentAddView import _comments_context
        ctx.update(_comments_context(record, request.user))
```

(The import is local to avoid circular imports; `ConfigRecordUpdateView.py` already imports from other `config.views` submodules via `views/` package.)

- [ ] **Step 5: Create `pipes/comments/templates/comments/_panel.html`**

First create the directory:

```bash
mkdir -p pipes/comments/templates/comments
```

Full template content:

```html
<div id="{{ panel_id }}"
     data-panel-id="{{ panel_id }}"
     data-add-url="{{ add_url }}"
     data-delete-url-prefix="{{ delete_url_prefix }}"
     data-edit-url-prefix="{{ edit_url_prefix }}">
  {% if panel_id == 'comments-panel' %}
  <div class="d-flex justify-content-between align-items-center mb-2">
    <h6 class="fw-semibold mb-0"><i class="fa-regular fa-comment me-2"></i>Comments</h6>
    <span class="badge bg-secondary" style="font-size:0.65rem;">{{ comments|length }}</span>
  </div>
  <p class="text-muted small mb-3">Leave notes for collaborators on this configuration.</p>
  {% else %}
  <p class="text-muted small mb-3">Leave notes for collaborators on this catalog.</p>
  {% endif %}

  {% if comments %}
  <div class="mb-3" style="max-height:2400px; overflow-y:auto;">
    {% for comment in comments %}
    <div class="comment p-3{% if not forloop.last %} mb-3 border-bottom pb-4{% endif %}{% if comment.pk == editing_pk %} comment--editing{% endif %}"
         data-comment-pk="{{ comment.pk }}">
      <div class="d-flex align-items-center justify-content-between mb-2">
        <div class="d-flex align-items-center gap-2">
          <div class="rounded-circle border d-flex align-items-center justify-content-center flex-shrink-0"
               style="width:32px;height:32px;background:#f0f4f8;">
            <i class="fa-solid fa-user" style="font-size:0.85rem;color:#6c757d;"></i>
          </div>
          <div>
            <span class="fw-semibold">{{ comment.user.get_full_name|default:comment.user.email }}</span>
            <span class="text-muted ms-2" style="font-size:0.75rem;">{{ comment.created_at|date:"M j, Y g:i A" }}</span>
            {% if comment.updated_at %}
            <span class="text-muted ms-1" style="font-size:0.75rem;"
                  title="Edited {{ comment.updated_at|date:'M j, Y g:i A' }}">· edited</span>
            {% endif %}
          </div>
        </div>
        <div class="d-flex align-items-center gap-2">
          <button type="button" class="comment-quote-btn"
                  data-content="{{ comment.content }}"
                  data-author="{{ comment.user.get_full_name|default:comment.user.email }}"
                  title="Quote reply">
            <i class="fa-solid fa-reply comment-quote-btn__icon"></i>
            <span class="comment-quote-btn__text">Quote Reply</span>
          </button>
          {% if comment.can_edit or request.user.is_superuser %}
          <div class="dropdown">
            <button type="button" class="btn btn-link p-0 text-muted" data-bs-toggle="dropdown"
                    style="font-size:0.9rem; text-decoration:none; line-height:1;" title="More">
              <i class="fa-solid fa-ellipsis"></i>
            </button>
            <ul class="dropdown-menu dropdown-menu-end shadow-sm" style="min-width:120px;font-size:0.85rem;">
              {% if comment.can_edit %}
              <li>
                <button type="button" class="dropdown-item comment-edit-trigger"
                        data-comment-pk="{{ comment.pk }}">
                  <i class="fa-solid fa-pen fa-xs me-2"></i>Edit
                </button>
              </li>
              {% endif %}
              {% if request.user.is_superuser %}
              <li>
                <button type="button" class="dropdown-item text-danger"
                        data-bs-toggle="modal"
                        data-bs-target="#deleteCommentModal-{{ panel_id }}"
                        data-comment-pk="{{ comment.pk }}">
                  <i class="fa-solid fa-trash fa-xs me-2"></i>Delete
                </button>
              </li>
              {% endif %}
            </ul>
          </div>
          {% endif %}
        </div>
      </div>
      {# View state #}
      <div class="comment-body" style="word-break:break-word; line-height:1.6;">{{ comment.content }}{# Never |safe — stored XSS risk #}</div>
      {# Edit state — prefilled server-side so JS never reads .comment-body after renderCommentBodies() rewrites it #}
      {% if comment.can_edit %}
      <form class="comment-edit"
            hx-post="{{ edit_url_prefix }}{{ comment.pk }}/edit/"
            hx-target="#{{ panel_id }}"
            hx-swap="outerHTML">
        {% csrf_token %}
        {% if comment_error and comment.pk == editing_pk %}
        <div class="alert alert-danger py-2 px-3 mb-2" style="font-size:0.8rem;">
          <i class="fa-solid fa-circle-exclamation me-1"></i>{{ comment_error }}
        </div>
        {% endif %}
        <textarea name="comment_content" class="form-control mb-2" rows="4"
                  style="resize:vertical;">{% if comment.pk == editing_pk %}{{ edit_draft }}{% else %}{{ comment.content }}{% endif %}</textarea>
        <div class="d-flex gap-2 mt-1">
          <button type="submit" class="btn btn-sm btn-primary px-3">
            <i class="fa-solid fa-floppy-disk me-1"></i>Save
          </button>
          <button type="button" class="btn btn-sm btn-outline-secondary comment-edit-cancel">
            Cancel
          </button>
        </div>
      </form>
      {% endif %}
    </div>
    {% endfor %}
  </div>
  {% else %}
  <p class="text-muted small mb-3">No comments yet.</p>
  {% endif %}

  {% if is_contributor %}
  <form hx-post="{{ add_url }}"
        hx-target="#{{ panel_id }}"
        hx-swap="outerHTML"
        hx-on::after-request="if(event.detail.successful){ var ta=this.querySelector('textarea[name=comment_content]'); if(ta) ta.value=''; }"
        class="mt-2">
    {% csrf_token %}
    {% if comment_error and not editing_pk %}
    <div class="alert alert-danger py-2 px-3 mb-2" style="font-size:0.8rem;">
      <i class="fa-solid fa-circle-exclamation me-1"></i>{{ comment_error }}
    </div>
    {% endif %}
    <textarea name="comment_content" class="comment-new-input form-control mb-2{% if comment_error and not editing_pk %} is-invalid{% endif %}"
              rows="4" placeholder="Add a comment…"
              style="resize:vertical;">{{ comment_draft|default:'' }}</textarea>
    <button type="submit" class="btn btn-sm btn-outline-primary px-3 mt-1">
      <i class="fa-solid fa-paper-plane me-1"></i>Post Comment
    </button>
  </form>
  {% else %}
  <p class="text-muted small mt-2 mb-0"><i class="fa-solid fa-lock me-1"></i>Viewer role — commenting requires Contributor or above.</p>
  {% endif %}
</div>

<!-- Delete comment confirmation modal -->
<div class="modal fade" id="deleteCommentModal-{{ panel_id }}" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title">
          <i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Comment
        </h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body small">
        Are you sure you want to delete this comment? This action cannot be undone.
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">
          <i class="fa-solid fa-xmark me-1"></i>Cancel
        </button>
        <form class="comment-delete-form d-inline" hx-target="#{{ panel_id }}" hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-danger btn-sm" data-bs-dismiss="modal">
            <i class="fa-solid fa-trash me-1"></i>Delete
          </button>
        </form>
      </div>
    </div>
  </div>
</div>
```

Note: the textarea for the "new comment" form uses class `comment-new-input` instead of a hardcoded `id` so both panels can coexist on the same page. The JS (Task 7) scopes the quote-reply fill to `.comment-new-input` within the panel.

- [ ] **Step 6: Update `config-record-update.html` to include the shared template**

In `pipes/config/templates/config-record-update.html`, change line 320:

From: `{% include "partials/_comments_panel.html" %}`
To: `{% include "comments/_panel.html" %}`

Also verify the `htmx:afterSettle` listener at line ~425. It checks `e.detail.target.id === 'comments-panel'` — this still works because `panel_id` remains `'comments-panel'` and the outer div's `id` is still `{{ panel_id }}`. No change needed there.

- [ ] **Step 7: Update `catalog-detail.html` to include the shared template**

In `pipes/catalog/templates/catalog-detail.html`, change line 428:

From: `{% include "partials/_catalog_comments_panel.html" %}`
To: `{% include "comments/_panel.html" %}`

- [ ] **Step 8: Delete the old app-specific partials**

```bash
rm pipes/config/templates/partials/_comments_panel.html
rm pipes/catalog/templates/partials/_catalog_comments_panel.html
```

- [ ] **Step 9: Run the Django system check and existing tests**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: system check passes, `Ran 8 tests — OK`.

- [ ] **Step 10: Commit**

```bash
git add pipes/comments/templates/ pipes/comments/views.py pipes/config/views/ConfigCommentAddView.py pipes/config/views/ConfigCommentDeleteView.py pipes/config/views/ConfigCommentEditView.py pipes/config/views/ConfigRecordUpdateView.py pipes/config/templates/config-record-update.html pipes/catalog/views/CatalogCommentAddView.py pipes/catalog/views/CatalogCommentDeleteView.py pipes/catalog/views/CatalogCommentEditView.py pipes/catalog/templates/catalog-detail.html
git rm pipes/config/templates/partials/_comments_panel.html pipes/catalog/templates/partials/_catalog_comments_panel.html
git commit -m "feat: consolidate comment templates into shared comments/_panel.html"
```

---

## Task 7: Extract comment JS into `pipes/comments/static/js/comments.js`

Move the inline `<script>` blocks from the now-deleted partials into a standalone file, scoped to the panel via `data-panel-id`, and add edit-toggle logic.

**Files:**
- Create: `pipes/comments/static/js/comments.js`
- Modify: `pipes/config/templates/config-record-update.html` — add `<script>` tag, remove old inline script if any remains
- Modify: `pipes/catalog/templates/catalog-detail.html` — add `<script>` tag

**Interfaces:**
- Produces: `window.initComments(panelEl)` — called on load and after HTMX swap for the given panel element

- [ ] **Step 1: Create the directory**

```bash
mkdir -p pipes/comments/static/js
```

- [ ] **Step 2: Create `pipes/comments/static/js/comments.js`**

```javascript
(function() {
  'use strict';

  function escapeHtml(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function renderCommentBodies(panel) {
    panel.querySelectorAll('.comment-body').forEach(function(el) {
      var raw = el.textContent;
      var lines = raw.split('\n');
      var html = '';
      var quoteLines = [];
      var authorLine = null;
      function flushQuote() {
        if (!authorLine && !quoteLines.length) return;
        if (authorLine && !quoteLines.length) {
          html += '<span class="comment-text-line">' + escapeHtml(authorLine) + '</span>';
          authorLine = null;
          return;
        }
        var authorHtml = '';
        if (authorLine) {
          var m = authorLine.match(/^\*\*(.+?)\*\* wrote:$/);
          var name = m ? m[1] : authorLine;
          authorHtml = '<div class="comment-quote-author">' + escapeHtml(name) + ' wrote:</div>';
        }
        html += '<div class="comment-quote-block">' + authorHtml + '<code>' +
          quoteLines.map(function(l) {
            return '<span>' + escapeHtml(l.replace(/^>\s?/, '')) + '</span>';
          }).join('') +
          '</code></div>';
        quoteLines = [];
        authorLine = null;
      }
      lines.forEach(function(line) {
        if (/^>\s?/.test(line)) {
          quoteLines.push(line);
        } else if (/^\*\*.+?\*\* wrote:$/.test(line)) {
          flushQuote();
          authorLine = line;
        } else {
          flushQuote();
          html += '<span class="comment-text-line">' + escapeHtml(line) + '</span>';
        }
      });
      flushQuote();
      el.innerHTML = html;
    });
  }

  function initComments(panel) {
    if (!panel) return;
    var panelId = panel.dataset.panelId;
    var deleteUrlPrefix = panel.dataset.deleteUrlPrefix;

    renderCommentBodies(panel);

    // Quote-reply: fill new-comment textarea from comment content
    panel.querySelectorAll('.comment-quote-btn').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var author = this.dataset.author;
        var content = this.dataset.content;
        var lines = content.split('\n').map(function(l) { return '> ' + l; }).join('\n');
        var input = panel.querySelector('.comment-new-input');
        if (!input) return;
        input.value = '**' + author + '** wrote:\n' + lines + '\n\n';
        input.focus();
        input.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    });

    // Delete modal: set hx-post on the delete form when modal opens
    var deleteModal = panel.parentElement
      ? panel.parentElement.querySelector('#deleteCommentModal-' + panelId)
      : null;
    // The modal is a sibling of the panel div in the DOM (rendered after it)
    if (!deleteModal) {
      deleteModal = document.getElementById('deleteCommentModal-' + panelId);
    }
    if (deleteModal) {
      deleteModal.addEventListener('show.bs.modal', function(event) {
        var pk = event.relatedTarget.dataset.commentPk;
        var form = deleteModal.querySelector('.comment-delete-form');
        form.setAttribute('hx-post', deleteUrlPrefix + pk + '/delete/');
        htmx.process(form);
      });
    }

    // Edit toggle: show/hide inline edit form
    panel.querySelectorAll('.comment-edit-trigger').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var pk = this.dataset.commentPk;
        var commentEl = panel.querySelector('.comment[data-comment-pk="' + pk + '"]');
        if (!commentEl) return;
        commentEl.classList.add('comment--editing');
        var ta = commentEl.querySelector('.comment-edit textarea');
        if (ta) {
          ta.focus();
          ta.setSelectionRange(ta.value.length, ta.value.length);
        }
      });
    });

    // Cancel edit: restore view state, reset textarea to original server value
    panel.querySelectorAll('.comment-edit-cancel').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var commentEl = this.closest('.comment');
        if (!commentEl) return;
        commentEl.classList.remove('comment--editing');
        var ta = commentEl.querySelector('.comment-edit textarea');
        if (ta) ta.value = ta.defaultValue;
      });
    });
  }

  // Expose for external call after HTMX swap
  window.initComments = initComments;

  // Auto-init on load for each panel on the page
  document.querySelectorAll('[data-panel-id]').forEach(function(panel) {
    initComments(panel);
  });

  // Re-init after HTMX swaps (the whole panel is replaced)
  document.body.addEventListener('htmx:afterSettle', function(e) {
    if (e.detail && e.detail.target && e.detail.target.dataset && e.detail.target.dataset.panelId) {
      initComments(e.detail.target);
    }
  });
})();
```

- [ ] **Step 3: Load `comments.js` in `config-record-update.html`**

Find where `configs.css` is loaded (line ~23). Add a script tag near the bottom of the template, before `{% endblock %}`:

```html
<script src="{% static 'js/comments.js' %}"></script>
```

Check if the old inline script block that was in `_comments_panel.html` is now gone (it was inside the partial, which is deleted). The only remaining comment-related JS in this template is the `htmx:afterSettle` height-sync block at line ~425 and the quote-popup IIFE — those stay untouched.

- [ ] **Step 4: Load `comments.js` in `catalog-detail.html`**

Add the same script tag near the bottom of `catalog-detail.html` before its `{% endblock %}`.

- [ ] **Step 5: Run Django system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add pipes/comments/static/js/comments.js pipes/config/templates/config-record-update.html pipes/catalog/templates/catalog-detail.html
git commit -m "feat: extract comment JS to comments.js with edit-toggle logic"
```

---

## Task 8: Extract comment CSS into `pipes/comments/static/css/comments.css`

Move comment-specific rules out of `configs.css` and `catalog.css` into a single shared file, and add edit state styles.

**Files:**
- Create: `pipes/comments/static/css/comments.css`
- Modify: `pipes/config/static/css/configs.css` — remove lines 156-232
- Modify: `pipes/catalog/static/css/catalog.css` — remove lines 390-472
- Modify: `pipes/config/templates/config-record-update.html` — add `<link>` for `comments.css`
- Modify: `pipes/catalog/templates/catalog-detail.html` — add `<link>` for `comments.css`

**Interfaces:**
- Produces: `.comment--editing .comment-body { display:none }`, `.comment--editing .comment-edit { display:block }`, `.comment-edit { display:none }` — the CSS that powers the inline edit toggle

- [ ] **Step 1: Create `pipes/comments/static/css/comments.css`**

```bash
mkdir -p pipes/comments/static/css
```

Full file content (the extracted shared rules plus new edit rules):

```css
/* Comment quote-reply button */
.comment-quote-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: none;
  border: 1px solid transparent;
  border-radius: 4px;
  padding: 1px 5px;
  color: #6c757d;
  font-size: 0.7rem;
  cursor: pointer;
  text-decoration: none;
  transition: color 0.15s, border-color 0.15s, background 0.15s;
}

.comment-quote-btn__icon {
  font-size: 0.65rem;
  transition: transform 0.15s ease;
}

.comment-quote-btn__text {
  white-space: nowrap;
}

.comment-quote-btn:hover {
  color: #0079C2;
  border-color: #0079C2;
  background: #f0f6fc;
}

.comment-quote-btn:hover .comment-quote-btn__icon {
  transform: translateX(-2px);
}

/* Comment body rendering */
.comment-body {
  word-break: break-word;
  line-height: 1.6;
}

.comment-text-line {
  display: block;
  white-space: pre-wrap;
}

.comment-quote-author {
  font-size: 0.75rem;
  font-weight: 600;
  color: #6c757d;
  margin-bottom: 4px;
}

.comment-quote-block {
  margin: 6px 0;
  border-left: 3px solid #adb5bd;
  background: #f6f8fa;
  border-radius: 6px;
  padding: 6px 10px;
  overflow-x: auto;
}

.comment-quote-block code {
  display: block;
  background: none;
  border: none;
  padding: 0;
  font-size: 0.8rem;
  color: #495057;
  font-family: inherit;
  line-height: 1.6;
}

.comment-quote-block code span {
  display: block;
  white-space: pre-wrap;
}

/* Inline edit state */
.comment-edit {
  display: none;
}

.comment--editing .comment-body {
  display: none;
}

.comment--editing .comment-edit {
  display: block;
}
```

- [ ] **Step 2: Remove comment rules from `configs.css`**

Delete lines 155-232 from `pipes/config/static/css/configs.css` (the block from `/* Comment quote-reply button */` through `}` closing `.comment-quote-block code span`). Leave everything before line 155 and from line 233 onward intact (the editor popup rules start at line 234).

- [ ] **Step 3: Remove comment rules from `catalog.css`**

Delete lines 389-472 from `pipes/catalog/static/css/catalog.css` (the section starting `/* Comment styles */` through `.comment-quote-block code span`). Verify by checking that `.editor-quote-popup` rules (config-only, not in catalog.css) are not touched.

- [ ] **Step 4: Add `<link>` for `comments.css` in both host templates**

In `pipes/config/templates/config-record-update.html`, add after the `configs.css` link (line ~23):

```html
<link rel="stylesheet" href="{% static 'css/comments.css' %}">
```

In `pipes/catalog/templates/catalog-detail.html`, add after the `catalog.css` link (line ~7):

```html
<link rel="stylesheet" href="{% static 'css/comments.css' %}">
```

- [ ] **Step 5: Run Django system check and existing comment tests**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
docker compose exec app python manage.py test pipes.config.tests.test_comment_views --settings pipes.settings.local
```

Expected: system check passes, `Ran 8 tests — OK`.

- [ ] **Step 6: Commit**

```bash
git add pipes/comments/static/css/comments.css pipes/config/static/css/configs.css pipes/catalog/static/css/catalog.css pipes/config/templates/config-record-update.html pipes/catalog/templates/catalog-detail.html
git commit -m "feat: extract comment CSS to comments.css with inline edit state rules"
```

---

## Task 9: Write edit tests — config surface

**Files:**
- Create: `pipes/comments/tests/__init__.py` (if it contains only a pass, it already exists — just ensure the directory is used)
- Create: `pipes/comments/tests/test_comment_edit.py`

**Interfaces:**
- Consumes: `ConfigCommentEditView` at `config_comment_edit`, `Comment` model with `updated_at`, `_bind_user_to_config` helper pattern

- [ ] **Step 1: Create `pipes/comments/tests/test_comment_edit.py`**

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
    group, _ = AccessGroup.objects.get_or_create(name=f'grp-edit-{user.pk}-{role_name}')
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(ConfigRecord)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=config.pk)


def _make_comment(config, user, content='original text'):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    return Comment.objects.create(
        content=content, user=user,
        content_type=ct, object_id=config.pk,
    )


class ConfigCommentEditViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('author', 'a@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        _bind_user_to_config(self.author, self.config, 'Contributor')
        self.comment = _make_comment(self.config, self.author)
        self.url = lambda pk: reverse('config_comment_edit', kwargs={'comment_pk': pk})

    def test_author_can_edit(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'updated text')
        self.assertIsNotNone(self.comment.updated_at)

    def test_noop_save_does_not_set_updated_at(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'original text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertIsNone(self.comment.updated_at)

    def test_non_author_admin_cannot_edit(self):
        admin = User.objects.create_user('admin', 'ad@test.com', 'pass')
        _bind_user_to_config(admin, self.config, 'Admin')
        self.client.force_login(admin)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_superuser_cannot_edit_others_comment(self):
        su = User.objects.create_superuser('su', 'su@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_author_demoted_to_viewer_cannot_edit(self):
        # Remove contributor binding, add viewer
        GroupResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(ConfigRecord),
            object_id=self.config.pk
        ).delete()
        _bind_user_to_config(self.author, self.config, 'Viewer')
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_empty_content_returns_error(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': '   '},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_over_length_returns_error(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'x' * 2001},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_missing_htmx_header_returns_400(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated'},
        )
        self.assertEqual(resp.status_code, 400)

    def test_idor_wrong_content_type_returns_404(self):
        # Create a Catalog comment with the same pk path as a config comment
        from pipes.catalog.models import Catalog
        catalog = Catalog.objects.create(name='Cat', created_by=self.author)
        ct = ContentType.objects.get_for_model(Catalog)
        catalog_comment = Comment.objects.create(
            content='catalog comment', user=self.author,
            content_type=ct, object_id=catalog.pk,
        )
        self.client.force_login(self.author)
        # Try to edit the catalog comment via the config edit endpoint
        resp = self.client.post(
            self.url(catalog_comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 404)
        catalog_comment.refresh_from_db()
        self.assertEqual(catalog_comment.content, 'catalog comment')
```

- [ ] **Step 2: Run the new tests**

```bash
docker compose exec app python manage.py test pipes.comments.tests.test_comment_edit --settings pipes.settings.local
```

Expected: `Ran 9 tests — OK`.

- [ ] **Step 3: Commit**

```bash
git add pipes/comments/tests/test_comment_edit.py
git commit -m "test: add config comment edit tests including IDOR regression"
```

---

## Task 10: Write catalog comment tests

**Files:**
- Create: `pipes/catalog/tests/test_catalog_comment_views.py`

**Interfaces:**
- Consumes: `CatalogCommentAddView`, `CatalogCommentEditView`, `CatalogCommentDeleteView`; `Catalog.objects.create`; `GroupResourceBinding` for catalog

- [ ] **Step 1: Create `pipes/catalog/tests/test_catalog_comment_views.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog
from pipes.comments.models import Comment


def _bind_user_to_catalog(user, catalog, role_name):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': {
        'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Admin': 4
    }.get(role_name, 1)})
    group, _ = AccessGroup.objects.get_or_create(name=f'cat-grp-{user.pk}-{role_name}')
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(Catalog)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=catalog.pk)


def _make_catalog_comment(catalog, user, content='original'):
    ct = ContentType.objects.get_for_model(Catalog)
    return Comment.objects.create(
        content=content, user=user, content_type=ct, object_id=catalog.pk,
    )


class CatalogCommentAddViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('cu', 'cu@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat', is_public=False, created_by=self.user)
        _bind_user_to_catalog(self.user, self.catalog, 'Contributor')
        self.client.force_login(self.user)
        self.url = reverse('catalog_comment_add', kwargs={'pk': self.catalog.pk})

    def test_add_comment_creates_record(self):
        resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertEqual(Comment.objects.filter(content_type=ct, object_id=self.catalog.pk, is_removed=False).count(), 1)

    def test_add_requires_htmx(self):
        resp = self.client.post(self.url, {'comment_content': 'hello'})
        self.assertEqual(resp.status_code, 400)

    def test_add_requires_contributor(self):
        viewer = User.objects.create_user('cv', 'cv@test.com', 'pass')
        _bind_user_to_catalog(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)


class CatalogCommentEditViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('ea', 'ea@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat2', is_public=False, created_by=self.author)
        _bind_user_to_catalog(self.author, self.catalog, 'Contributor')
        self.comment = _make_catalog_comment(self.catalog, self.author)
        self.client.force_login(self.author)
        self.url = lambda pk: reverse('catalog_comment_edit', kwargs={'comment_pk': pk})

    def test_author_can_edit(self):
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'updated')
        self.assertIsNotNone(self.comment.updated_at)

    def test_non_author_cannot_edit(self):
        other = User.objects.create_user('ot', 'ot@test.com', 'pass')
        _bind_user_to_catalog(other, self.catalog, 'Admin')
        self.client.force_login(other)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_idor_wrong_content_type_returns_404(self):
        from pipes.config.models import ConfigRecord
        config = ConfigRecord.objects.create(
            name='Cfg', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        config_comment = Comment.objects.create(
            content='config comment', user=self.author,
            content_type=ct, object_id=config.pk,
        )
        resp = self.client.post(
            self.url(config_comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 404)


class CatalogCommentDeleteViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('da', 'da@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat3', is_public=False, created_by=self.author)
        _bind_user_to_catalog(self.author, self.catalog, 'Contributor')
        self.comment = _make_catalog_comment(self.catalog, self.author)
        self.url = lambda pk: reverse('catalog_comment_delete', kwargs={'comment_pk': pk})

    def test_superuser_can_delete(self):
        su = User.objects.create_superuser('su2', 'su2@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(self.url(self.comment.pk), HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_delete_requires_htmx(self):
        su = User.objects.create_superuser('su3', 'su3@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(self.url(self.comment.pk))
        self.assertEqual(resp.status_code, 400)
```

- [ ] **Step 2: Run the new catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_comment_views --settings pipes.settings.local
```

Expected: `Ran 8 tests — OK`.

- [ ] **Step 3: Run the full comment test suite**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_comment_views pipes.comments.tests.test_comment_edit pipes.catalog.tests.test_catalog_comment_views --settings pipes.settings.local
```

Expected: `Ran 25 tests — OK`.

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/tests/test_catalog_comment_views.py
git commit -m "test: add catalog comment add/edit/delete tests"
```

---

## Task 11: Update documentation

**Files:**
- Modify: `docs/ADRs/0005-config-intake.md`
- Modify: `docs/ADRs/0012-catalog-design.md`
- Modify: `docs/claude/02-project-structures.md`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Update ADR 0005**

In `docs/ADRs/0005-config-intake.md`:

1. Update the `**Updated:**` date line to include `2026-08-03`.
2. Find the `**Comments system:**` bullet (line ~461). Replace it with:

```
**Comments system:** `ConfigCommentAddView` / `ConfigCommentEditView` / `ConfigCommentDeleteView` at
`/configs/<pk>/comments/add/`, `/configs/comments/<pk>/edit/`, `/configs/comments/<pk>/delete/`;
all three require `HX-Request`, re-render the full `comments/_panel.html` panel partial (shared with
catalog) with `hx-swap="outerHTML"` on `#comments-panel`; `Comment.content` max 2000 chars (view-
enforced, not model-level); `Comment.updated_at` nullable — set only on actual content change; Viewer
role locked out of add and edit; edit is author-only + Contributor+; delete is author-or-Admin (backend)
/ superuser-only (UI); over-length inline error preserves draft; `comment_error` / `comment_draft`
for add errors, `comment_error` / `edit_draft` / `editing_pk` (int) for edit errors; CodeMirror
quote popup (mouseup + 400 ms) fills the new-comment textarea; `· edited` marker with tooltip on
`comment.updated_at`; blockquote `> ` lines rendered as styled blocks by `renderCommentBodies()` in
`comments.js`; `comments.js` re-inits on `htmx:afterSettle`; `comments.css` loaded per page.
```

- [ ] **Step 2: Update ADR 0012**

In `docs/ADRs/0012-catalog-design.md`:

1. Update `**Updated:**` date line to include `2026-08-03`.
2. Find §19 "Catalog Comments" (line ~411). Replace the section body with updated text covering:
   - Same three views as config (add/edit/delete), URL patterns with `catalog_comment_*` names
   - `_catalog_comments_context(catalog, user)` helper builds context with `can_edit` annotation
   - Shared panel template `comments/_panel.html`, panel id `catalog-comments-panel`
   - Edit: author + Contributor+; delete: author-or-Admin / superuser-UI-only (unchanged)
   - `comment.updated_at` nullable; `· edited` marker
   - `{{ comment.content }}` never `|safe`
3. Remove or correct the stale line claiming `HX-Trigger: {"commentAdded": true}` is sent — it is not.

- [ ] **Step 3: Update `docs/claude/02-project-structures.md`**

Find the `config` module paragraph (line ~14) and `catalog` module paragraph (line ~17). For each, update the comment system description to mention the edit view, the shared `comments/_panel.html`, and the `updated_at` / `· edited` behavior.

- [ ] **Step 4: Update CLAUDE.md**

In the project structure tree, add to the `pipes/comments/` entry:

```
├── comments/               # Generic Comment model; CommentPanelMixin + base Add/Edit/Delete views
│   ├── migrations/         # 0001_initial, 0002_comment_updated_at
│   ├── static/
│   │   ├── css/comments.css   # shared comment styles (quote-btn, body rendering, edit toggle)
│   │   └── js/comments.js     # initComments(), renderCommentBodies(), edit toggle, quote-reply
│   ├── templates/comments/
│   │   └── _panel.html     # shared panel partial used by config and catalog surfaces
│   ├── tests/              # test_comment_edit.py — edit + IDOR regression tests
│   └── views.py            # CommentPanelMixin, CommentAddBaseView, CommentEditBaseView, CommentDeleteBaseView
```

Also update the `config` module line (removing reference to `partials/_comments_panel.html`) and the `catalog` module line (removing reference to `partials/_catalog_comments_panel.html`).

- [ ] **Step 5: Commit**

```bash
git add docs/ADRs/0005-config-intake.md docs/ADRs/0012-catalog-design.md docs/claude/02-project-structures.md CLAUDE.md
git commit -m "docs: update ADR 0005, 0012, module docs, CLAUDE.md for comment edit feature"
```

---

## Self-Review Checklist

All spec requirements traced to tasks:

| Spec requirement | Task |
|---|---|
| `updated_at` nullable field + migration | Task 2 |
| `CommentPanelMixin` + 3 base views | Task 3 |
| Config app wired to shared base | Task 4 |
| Catalog app wired to shared base | Task 5 |
| Shared `comments/_panel.html` | Task 6 |
| Edit: author + Contributor+ gate | Task 3 (`CommentEditBaseView`) |
| Editing_pk as int | Task 3 (`int(comment_pk)`) |
| `· edited` marker with tooltip | Task 6 (template) |
| No-op save doesn't set `updated_at` | Task 3 (`if content != comment.content`) |
| IDOR fix: content_type filter | Task 3 (`CommentDeleteBaseView` + `CommentEditBaseView`) |
| Dropdown: Edit for author, Delete for superuser | Task 6 (template) |
| Inline editor prefilled server-side | Task 6 (server-rendered `<textarea>`) |
| Edit toggle JS (add/cancel/init on swap) | Task 7 |
| `comments.css` with `.comment--editing` | Task 8 |
| Fix red baseline test | Task 1 |
| Config edit tests incl. IDOR | Task 9 |
| Catalog add/edit/delete tests | Task 10 |
| ADR 0005, 0012, module docs, CLAUDE.md | Task 11 |
| Drop stale `HX-Trigger: commentAdded` claim | Task 11 (ADR 0012) |
