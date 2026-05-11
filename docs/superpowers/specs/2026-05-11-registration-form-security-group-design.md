# Registration Form — Account Security Group Design Spec

**Date:** 2026-05-11  
**Status:** Approved

---

## Overview

Replace the "Password" heading + `<hr>` separator with a visually distinct `bg-light` card panel labelled "Account Security". This removes the redundant double-use of the word "Password" and makes the group boundary unmistakable.

---

## Layout

**Group 1 — Personal Info** (no wrapper, plain card body)

1. First Name
2. Last Name
3. Email
4. Organization

**Group 2 — Account Security** (wrapped in a `bg-light` card panel)

```html
<div class="card bg-light rounded p-3 mt-4">
  <h6 class="text-muted mb-3">Account Security</h6>
  <!-- Password field -->
  <!-- Confirm Password field -->
</div>
```

- The panel heading is `"Account Security"` — no field is labeled "Password" twice.
- The `<hr>` from the previous iteration is removed; the card border serves as the separator.
- Password and Confirm Password field labels remain `"Password"` and `"Confirm Password"` respectively, with `<span class="text-danger">*</span>` required indicators.

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/account/templates/register.html` | Replace `<h6>Password</h6><hr>` with `<div class="card bg-light rounded p-3 mt-4">` wrapping both password fields |
| `pipes/account/tests.py` | Update `test_register_page_has_password_section_heading` to assert `"Account Security"` appears before `id_password1` |

No changes to `forms.py`, models, or views.

---

## Testing

- `test_register_page_has_password_section_heading` — updated to check `"Account Security"` appears in the DOM before `id="id_password1"`
- All existing 38 tests continue to pass
