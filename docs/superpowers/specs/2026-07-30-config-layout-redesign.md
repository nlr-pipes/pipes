# Config Create/Edit Layout Redesign

**Date:** 2026-07-30
**Scope:** `pipes/config` — create and update templates, comments integration, layout refactor

---

## Overview

Redesign the config create and edit/update pages with a consistent two-column layout. The create page gains a blocking input-method modal. The edit page gains a right-column sidebar with Collaborators and Comments.

---

## 1. Layout

Both pages use a two-column Bootstrap grid:

- **Left col (`col-lg-8`):** Name + Format on one row, CodeMirror editor below, action buttons at the bottom.
- **Right col (`col-lg-4`):** Empty on create. On update: Collaborators card stacked above Comments card.

The "Config Context" panel remains full-width above the two columns, unchanged.

The existing left-col-4 Collaborators section in `config-record-update.html` moves to the right column. No content is removed — only repositioned.

---

## 2. Name + Format Row (both pages)

Replace the current vertical stacking of Name, Format, Upload with a horizontal row at the top of the left column:

```
[ Name (text input, flex-grow) ]  [ Format: TOML | JSON | YAML ]
```

Both fields in a single `d-flex align-items-end gap-3` row. Name takes most of the width (`flex-grow-1`), Format tiles sit flush right.

The Upload File trigger moves below the editor, next to the Save button(s), as a secondary action (icon button or small link — "Replace with file…").

---

## 3. Input Method Modal (create page only)

A Bootstrap modal with `data-bs-backdrop="static" data-bs-keyboard="false"` opens automatically on page load via `new bootstrap.Modal(...).show()`.

Modal contains two side-by-side cards:

| Card | Icon | Label |
|------|------|-------|
| Upload File | `fa-arrow-up-from-bracket` | Upload File |
| Manual Input | `fa-keyboard` | Manual Input |

**Upload File flow:**
1. Modal closes.
2. Hidden `<input type="file">` `.click()` fires immediately.
3. `change` listener: if a file is selected → populate editor, set format, set name (if blank). If no file selected (user cancelled) → reopen modal via `bootstrap.Modal.getInstance(...).show()`.

**Manual Input flow:**
1. Modal closes.
2. Editor becomes editable.

**Editor lock:** CodeMirror initialises with `readOnly: true` and a CSS overlay (`#editor-overlay`, `position:absolute`, semi-transparent) covers the editor area until a method is chosen. On modal resolution, overlay is hidden and `editor.setOption('readOnly', false)`.

The update page renders no modal — editor initialises normally (or `readOnly: true` if `SUBMITTED`).

---

## 4. Action Buttons (both pages)

Moved below the editor in the left column, replacing the current top-right action tiles. Layout:

**Create page:**
```
[ Save Config (primary) ]   [ Upload File (secondary, small) ]
```

**Update page:**
```
[ Validate & Save ]   [ Submit & Create / Submit to Catalog ]   [ Upload File ]
```

Buttons are `btn` standard style (not the current `action-tile` grid). Upload File becomes a small secondary button with `fa-arrow-up-from-bracket` icon.

---

## 5. Comments Panel (update page only)

Located in the right column, below the Collaborators card. Wrapped in `<div id="comments-panel">`.

### Display

- List of non-removed comments, newest first (matches `Comment.Meta.ordering`).
- Each comment shows: author name, relative timestamp, comment text, and a delete button (author or Admin only).
- Empty state: "No comments yet."

### Add Comment

A plain `<textarea>` (not TinyMCE) with a Submit button. The `Comment.content` `HTMLField` stores plain text — no rich formatting in this UI.

- `hx-post="{% url 'config_comment_add' record.pk %}"`
- `hx-target="#comments-panel"`
- `hx-swap="outerHTML"`
- Clears textarea on success.

### Delete Comment

Per-comment delete button:

- `hx-post="{% url 'config_comment_delete' comment.pk %}"`
- `hx-target="#comments-panel"`
- `hx-swap="outerHTML"`
- Visible only to comment author or Admin.
- Server sets `is_removed=True` (soft delete).

### Partial Template

`pipes/config/templates/partials/_comments_panel.html` — rendered server-side, swapped in full by both add and delete HTMX responses.

---

## 6. New URLs and Views

Two new URL patterns in `pipes/config/urls.py`:

| URL | Name | View | Method |
|-----|------|------|--------|
| `configs/<pk>/comments/add/` | `config_comment_add` | `ConfigCommentAddView` | POST |
| `configs/comments/<comment_pk>/delete/` | `config_comment_delete` | `ConfigCommentDeleteView` | POST |

Both views return the `_comments_panel.html` partial for the target `ConfigRecord`. HTMX request check via `request.headers.get('HX-Request')`.

**Access:**
- Add: Contributor+ (min_level=2) on the config record's access group.
- Delete: comment author OR Admin (min_level=4). Server enforces; 403 on violation.

---

## 7. Files Changed

| File | Change |
|------|--------|
| `pipes/config/templates/config-record-create.html` | New layout, input method modal, editor lock |
| `pipes/config/templates/config-record-update.html` | New layout, right column with collaborators + comments |
| `pipes/config/templates/partials/_comments_panel.html` | New partial |
| `pipes/config/views/ConfigCommentAddView.py` | New |
| `pipes/config/views/ConfigCommentDeleteView.py` | New |
| `pipes/config/views/__init__.py` | Register new views |
| `pipes/config/urls.py` | Two new URL patterns |
| `pipes/config/static/css/configs.css` | Editor overlay, updated action button styles |

No model changes. No migrations needed (comments model already exists with `GenericRelation` on `ConfigRecord`).

---

## 8. Out of Scope

- Template input method (deferred, noted in brief).
- Comment editing (only add and soft-delete).
- Rich text / TinyMCE in comment input.
- Comments on the create page (no record pk exists yet).
