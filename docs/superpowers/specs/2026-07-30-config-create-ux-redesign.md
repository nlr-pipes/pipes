# Config Create Page UX Redesign

**Date:** 2026-07-30
**Scope:** `pipes/config/templates/config-record-create.html` + `pipes/config/static/css/configs.css`

---

## Problem

The current create page gates the editor behind a method-chooser interaction. The user must pick "Upload File" or "Manual Input" before seeing the editor. This adds friction with no benefit — the editor is the task, not a reward for completing a prior step.

---

## Design

### Layout

Two-column grid matching the edit page: `col-lg-8` left, `col-lg-4` right.

**Right column:** completely empty — no card, no placeholder, no dashed border, no text. Whitespace only. The column structure is preserved for visual consistency with the edit page.

### Left Column: Toolbar Row

Single row at the top of the left column containing all controls:

```
[ Name (flex-grow)  ]  [ TOML | JSON | YAML ]  [ ↑ Upload File ]
```

- Name: `flex-grow-1` text input
- Format: existing `fmt-tile` radio buttons
- Upload: small `btn btn-sm btn-outline-secondary` button, rightmost in the row
- All three items baseline-aligned via `d-flex align-items-end gap-3`

Clicking Upload opens the hidden `<input type="file">`. On file select:
- Content populates the editor
- Format auto-detected from file extension (TOML/JSON/YAML/YML)
- Name auto-filled from filename if the Name field is blank
- Editor mode updated to match detected format

### Left Column: Editor

CodeMirror editor immediately visible and editable on page load — no gating, no overlay, no chooser. Fills remaining height below the toolbar row using the existing `fitEditorToFooter()` pattern.

### Left Column: Save Button

Existing `action-tile` Save Config button below the editor, unchanged.

### Method Chooser Removal

The `#method-chooser` div, `#editor-wrapper` hidden-until-chosen pattern, and all associated JS (showEditor, modal logic) are removed entirely. The editor initialises with `readOnly: false`.

### CSS Changes

Remove `.method-card`, `.method-card:hover`, `.method-card-icon`, `.method-card-label` rules — no longer needed.

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/config/templates/config-record-create.html` | Remove method chooser, show editor immediately, upload button inline in toolbar row, right column empty |
| `pipes/config/static/css/configs.css` | Remove `.method-card*` rules |

No view, URL, or model changes. No migrations.
