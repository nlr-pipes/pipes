# Comment Edit — Design

**Date:** 2026-08-03
**Status:** Approved

## Goal

Let a user edit their own comment after posting it, on both surfaces that have comments today
(config records and catalogs), via an inline in-place editor.

Because the comment machinery is currently duplicated across `pipes/config` and `pipes/catalog`
(views, panel template, inline JS, CSS — four near-identical copies), the edit feature is built on
top of a shared extraction rather than added twice. The extraction is in scope: it is the difference
between edit landing in one place and edit landing in two.

## Decisions

| Question | Decision |
|---|---|
| Who can edit | Author only, no time limit. Superusers cannot edit others' comments. |
| Additional gate | Author must also currently hold Contributor+ (`min_level=2`) on the target object. |
| Edit UI | Inline in-place textarea with Save / Cancel, replacing the comment body. |
| Prefill source | Server-rendered `<textarea>` (see "Why not read the DOM" below). |
| Edit trail | Nullable `updated_at` field plus a `· edited` marker with the edit time in a tooltip. |
| Revision history | Out of scope. The prior text is not retained. |
| Duplication | Extract shared base into `pipes/comments/` first, then add edit once. |
| Pre-existing fixes | The missing `content_type` check on comment lookup (an IDOR), and the failing payload key in `test_comment_views.py`. |

### Why the Contributor+ gate on edit

Editing is a write. The same object-level write gate that governs posting a comment should govern
rewriting one. A user demoted to Viewer keeps their existing comments but loses the Edit affordance,
consistent with having already lost the post box. Both the template gate and the backend check apply
the author condition and the role condition, so the UI never offers an action the backend refuses.

### Why not read the original text from the DOM

`renderCommentBodies()` in the panel's inline script sets `el.innerHTML = html` on every
`.comment-body`, converting `>`-prefixed lines into blockquote markup. After it runs, that element's
`textContent` no longer round-trips to the original comment text. The inline editor is therefore
prefilled from a server-rendered `<textarea>`, never from `.comment-body`. Cancel restores the
textarea's `defaultValue`, which is the true original rather than a half-typed draft.

## Data Model

`pipes/comments/models.py`, migration `0002`:

```python
updated_at = models.DateTimeField(verbose_name='Updated At', null=True, blank=True)
```

`NULL` means never edited — that is the entire "edited" signal; no separate boolean. A save that does
not change the content performs no write, so a no-op save never falsely marks a comment as edited.

`CommentAdmin`: add `updated_at` to `list_display` and to `readonly_fields`.

Note the 2000-character cap is not a model constraint — `content` is a bare `TextField` and the cap is
enforced in the views. The edit path enforces the same cap the add path does.

## Shared View Layer

New `pipes/comments/views.py`:

```
CommentPanelMixin          # target resolution + role flags + context builder + panel re-render
├─ CommentAddBaseView      # POST comment_content → create
├─ CommentEditBaseView     # POST comment_content → update own comment   (new)
└─ CommentDeleteBaseView   # POST → is_removed = True
```

The mixin owns everything currently duplicated: the `HX-Request` 400 guard, the 2000-character cap,
the `is_admin` / `is_contributor` role flags, the comments queryset
(`is_removed=False`, `select_related('user')`, `order_by('created_at')`), and the whole-panel
re-render. It annotates `comment.can_edit` on each comment so the shared template stays declarative.

Two subclass hooks absorb the genuine differences between surfaces:

- `get_target(request, pk)` — config uses a bare `get_object_or_404(ConfigRecord, pk=pk)`;
  catalog scopes through `get_object_or_404(get_visible_catalogs(request.user), pk=pk)`.
- `get_extra_context()` — the intro line and whether the heading/count-badge block renders.

Subclasses are declarative:

```python
class ConfigCommentEditView(CommentEditBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
```

The existing `ConfigCommentAddView`, `CatalogCommentAddView`, `ConfigCommentDeleteView`, and
`CatalogCommentDeleteView` shrink to subclasses of this shape. New views are exported from
`pipes/config/views/__init__.py` and `pipes/catalog/views/__init__.py`, which use explicit re-exports.

The module-level `_comments_context(record, user)` and `_catalog_comments_context(catalog, user)`
helpers remain as thin wrappers around the mixin's context builder, because
`ConfigRecordUpdateView` (line 173) and `CatalogDetailView` (line 74) import them for page GETs.
`ConfigRecordUpdateView` currently inlines an equivalent queryset instead of calling the helper; it
switches to the helper so the annotated `can_edit` flag is present on the initial page render too.

### The IDOR fix

Comment lookup in the mixin filters on content type:

```python
ct = ContentType.objects.get_for_model(self.model)
comment = get_object_or_404(Comment, pk=comment_pk, content_type=ct, is_removed=False)
```

Today `ConfigCommentDeleteView` does `get_object_or_404(ConfigRecord, pk=comment.object_id)` with no
content-type check, so a `Catalog` comment with `object_id=5` resolves against `ConfigRecord` 5 — an
Admin on that config can soft-delete a comment belonging to an unrelated catalog. Placing the lookup
in the shared mixin fixes edit and the existing delete bug on both surfaces at once.

## Edit Flow

```
click Edit    → JS adds .comment--editing to the wrapper (no request)
click Cancel  → JS removes it, textarea reset to defaultValue (no request)
click Save    → POST comment_content → hx-swap outerHTML → #<panel_id>
```

Save returns the whole panel, matching the contract add and delete already use. On success the panel
re-renders in view state, which is what closes the editor.

| Input | Result |
|---|---|
| Valid and changed | `content` updated, `updated_at = timezone.now()`, panel re-renders in view state |
| Valid but unchanged | No write; `updated_at` untouched |
| Empty or whitespace-only | 200, panel re-renders with that editor open, draft preserved, error "Comment cannot be empty." |
| Over 2000 characters | 200, same re-render, error "Comment is too long (N / 2000 characters). Please shorten it." |
| Not the author | 403 |
| Author but not Contributor+ | 403 |
| Missing `HX-Request` header | 400 |
| `comment_pk` of a different content type | 404 |

Reopening the correct editor after an error uses two new context variables, `editing_pk` and
`edit_draft`, mirroring the `comment_error` / `comment_draft` pattern the add path already uses. The
panel applies `.comment--editing` to the comment whose pk equals `editing_pk`. `editing_pk` must be
an `int`, not the raw string from the URL kwarg, or the template's `comment.pk == editing_pk`
comparison silently never matches.

### Permissions summary

| Action | Backend rule | UI visibility |
|---|---|---|
| Add | `is_superuser or min_level=2` | form shown when `is_contributor` |
| Edit | `comment.user == request.user and (is_superuser or min_level=2)` | `comment.can_edit` |
| Delete | `comment.user == request.user or is_superuser or min_level=4` | `is_superuser` only (unchanged) |

Delete permissions are deliberately left exactly as they are, backend and template both.

### URLs

```
configs/comments/<int:comment_pk>/edit/     name='config_comment_edit'
catalogs/comments/<int:comment_pk>/edit/    name='catalog_comment_edit'
```

## Templates

One shared pair replaces both app copies:

```
pipes/comments/templates/comments/_panel.html     # header, comment loop, post form, delete modal
pipes/comments/templates/comments/_comment.html   # single comment: view state + edit state
```

Parameterized by mixin-supplied context: `panel_id`, `add_url`, `edit_url_prefix`,
`delete_url_prefix`, `intro_text`, `show_header`, `input_id`, `delete_modal_id`.

`pipes/config/templates/partials/_comments_panel.html` and
`pipes/catalog/templates/partials/_catalog_comments_panel.html` are deleted. The two host templates —
`config-record-update.html` (line 317) and `catalog-detail.html` (line 422) — include
`comments/_panel.html` with their surface's context instead.

Both keep their current root element ids (`comments-panel`, `catalog-comments-panel`), so existing
`hx-target` values and the `htmx:afterSettle` editor-height sync at `config-record-update.html:425`
work unchanged.

Per-comment markup:

```html
<div class="comment{% if comment.pk == editing_pk %} comment--editing{% endif %}"
     data-comment-pk="{{ comment.pk }}">
  {# header: avatar, name, created_at, · edited marker, quote button, actions dropdown #}
  <div class="comment-body">{{ comment.content }}</div>
  {% if comment.can_edit %}
  <form class="comment-edit"
        hx-post="{{ edit_url_prefix }}{{ comment.pk }}/edit/"
        hx-target="#{{ panel_id }}" hx-swap="outerHTML">
    {% csrf_token %}
    <textarea name="comment_content">{{ comment.content }}</textarea>
    <button type="submit">Save</button>
    <button type="button" class="comment-edit-cancel">Cancel</button>
  </form>
  {% endif %}
</div>
```

The edited marker: `<span title="Edited {{ comment.updated_at|date:'M j, Y g:i A' }}">· edited</span>`,
rendered only when `comment.updated_at` is set.

`{{ comment.content }}` is never piped through `|safe`, in the body div or the textarea. The existing
comment in the template warning against this is preserved.

### Actions dropdown gate

The dropdown currently sits behind `{% if request.user.is_superuser %}`, which would hide Edit from
every non-superuser author. It becomes:

```
{% if comment.can_edit or request.user.is_superuser %}
    Edit    → {% if comment.can_edit %}
    Delete  → {% if request.user.is_superuser %}
{% endif %}
```

Delete visibility is identical to today. The dropdown now also appears for authors, containing only
an Edit item.

## JavaScript

Both inline `<script>` blocks are replaced by `pipes/comments/static/js/comments.js`, loaded by the
two host templates. It carries over `escapeHtml`, `renderCommentBodies`, quote-reply wiring, and
delete-modal wiring, scoping selectors to the panel via a `data-panel-id` attribute instead of the
hardcoded `#catalog-comments-panel` prefixes and hardcoded delete URL strings used today. Delete and
edit URL prefixes come from `data-` attributes on the panel element.

New behavior:

- **Edit toggle** — adds `comment--editing` to the `.comment` wrapper, focuses the textarea, places
  the caret at the end.
- **Cancel** — resets the textarea to `defaultValue` and removes the class.
- **Init** — an idempotent `initComments()` called on load and again after each HTMX swap, since the
  whole panel is replaced on every add, edit, and delete.

## CSS

New `pipes/comments/static/css/comments.css` holds the comment rules currently duplicated in
`configs.css:157-233` and `catalog.css:390-472` (`.comment-quote-btn` and modifiers, `.comment-body`,
`.comment-text-line`, `.comment-quote-author`, `.comment-quote-block`), plus new `.comment-edit`,
`.comment--editing`, and `.comment-edit-cancel` rules that swap which of the view and edit states is
visible.

Those blocks are removed from both app stylesheets. The CodeMirror editor-popup rules
(`.editor-quote-popup`, `.editor-quote-btn`, `configs.css:236-329`) stay in `configs.css` — they
belong to the config editor, not to comments.

Stylesheets load per-page in this project, so `config-record-update.html` and `catalog-detail.html`
each add a `<link>` for `css/comments.css`.

## Testing

Run with `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`.

**New — `pipes/comments/tests/test_comment_views.py`** (shared behavior, exercised through both
surfaces since the base views are abstract):

- Author edits own comment: content updated, `updated_at` set.
- Save with unchanged content: no write, `updated_at` stays `NULL`.
- Non-author Admin: 403, content unchanged.
- Non-author superuser: 403, content unchanged.
- Author demoted to Viewer: 403.
- Missing `HX-Request`: 400.
- Over-length: 200, error in response, content unchanged.
- Empty and whitespace-only: 200, error in response, content unchanged.
- Cross-content-type `comment_pk`: 404 — the IDOR regression test, asserted for both edit and delete.
- An edited comment renders the `edited` marker; an unedited one does not.

**New — `pipes/catalog/tests/test_catalog_comment_views.py`**: catalog add, edit, and delete, which
have no coverage today.

**Extended — `pipes/config/tests/test_comment_views.py`**: the payload-key fix from Step 0, plus
config edit cases. Reuse the existing `_bind_user_to_config(user, config, role_name)` helper at
line 11.

All new tests use `comment_content` as the payload key, matching what the views actually read.

## Step 0 — Get the Suite Green First

`pipes/config/tests/test_comment_views.py` is **red on this branch**. Verified 2026-08-03:

```
FAIL: test_add_comment_creates_record
AssertionError: 0 != 1
Ran 8 tests — FAILED (failures=1)
```

The tests POST `{'content': ...}` (lines 32, 37, 44, 48) while the view reads `comment_content`, so
the add view receives an empty string and creates nothing, while the test asserts one comment exists.
The other three tests in that class pass regardless of the key, because they assert on status codes or
on zero comments.

Fix the payload key to `comment_content` in all four places and confirm 8/8 green **before** starting
the extraction. Without a trustworthy baseline there is no way to distinguish a regression introduced
by the refactor from this pre-existing failure.

## Known Issues Left Alone

Recorded so it does not read as an oversight.

**Delete gate asymmetry.** The backend permits author-or-admin deletes, but the template renders the
delete button only for superusers, so the author-can-delete path is unreachable from the UI. Left
exactly as-is by decision; this design does not change delete behavior on either layer.

## Documentation Updates

Same commit as the implementation:

- `docs/ADRs/0005-config-intake.md` — the comments bullet at line 461: edit endpoint, permissions,
  inline editor, `updated_at`. Update the `Updated:` date.
- `docs/ADRs/0012-catalog-design.md` — §19 "Catalog Comments" (lines 411-437): same additions. Also
  drop the stale claim at line 426 that the add view responds with
  `HX-Trigger: {"commentAdded": true}` — neither `HX-Trigger` nor `commentAdded` appears anywhere in
  the codebase. Update the `Updated:` date.
- `docs/claude/02-project-structures.md` — the config module line (14) and catalog module line (17).
- `CLAUDE.md` — the project structure tree, for the new `pipes/comments/` views, templates, and
  static files.

A dedicated comments ADR is not created; comments remain documented as subsections of 0005 and 0012,
matching the current arrangement.
