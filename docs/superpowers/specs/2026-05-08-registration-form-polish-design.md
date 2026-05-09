# Registration Form Polish — Design Spec

**Date:** 2026-05-08  
**Status:** Approved

---

## Overview

Three small improvements to the registration form and codebase-wide label consistency.

---

## Changes

### 1. Rename NREL → NLR

| File | Location | Change |
|------|----------|--------|
| `pipes/account/templates/register.html` | Organization placeholder | `"e.g. NREL"` → `"e.g. NLR"` |
| `pipes/account/tests.py` | Test organization strings (4 occurrences) | `"NREL"` → `"NLR"` |
| `pipes/base/templates/base.html` | YouTube `aria-label` | `"NREL"` → `"NLR"` |
| `docs/superpowers/specs/2026-05-08-registration-improvement-design.md` | Example text | `"NREL"` → `"NLR"` |

External URLs (e.g. `youtube.com/user/NRELPR/`) are not changed — they are third-party URLs outside our control.

### 2. Required field asterisks

Add `<span class="text-danger">*</span>` after the label text on all 6 fields in `register.html`:
Email, First Name, Last Name, Organization, Password, Confirm Password.

### 3. Field order

Reorder to: **Email**, First Name + Last Name (side-by-side row), Organization, Password, Confirm Password.

Updated in both `register.html` (visual order) and `forms.py` (field declaration order, which controls tab order).

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/account/forms.py` | Reorder field declarations: email first |
| `pipes/account/templates/register.html` | Reorder fields; add `*` to all labels |
| `pipes/account/tests.py` | Replace `"NREL"` → `"NLR"` |
| `pipes/base/templates/base.html` | Replace `"NREL"` → `"NLR"` in aria-label |
| `docs/superpowers/specs/2026-05-08-registration-improvement-design.md` | Replace example `"NREL"` → `"NLR"` |

---

## Testing

No new tests needed. Existing tests cover form validity and template rendering. Update test organization strings from `"NREL"` to `"NLR"` so tests remain green.
