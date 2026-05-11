# Registration Form Layout — Design Spec

**Date:** 2026-05-11  
**Status:** Approved

---

## Overview

Improve the registration form layout for clarity and professionalism. Fields are reorganized into two logical groups: personal information (first name, last name, email, organization) and password (password, confirm password). The groups are separated by a small muted section heading with a hairline divider.

---

## Field Order

| Position | Field | Width |
|----------|-------|-------|
| 1 | First Name | Full width |
| 2 | Last Name | Full width |
| 3 | Email | Full width |
| 4 | Organization | Full width, placeholder `e.g. NLR` |
| — | Section heading: "Password" + `<hr>` | — |
| 5 | Password | Full width |
| 6 | Confirm Password | Full width |

---

## Section Separator

A small muted heading with a hairline rule between the two groups:

```html
<h6 class="text-muted mt-4 mb-2">Password</h6>
<hr class="mt-0 mb-3">
```

No second card, no background color change — just the heading and rule.

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/account/templates/register.html` | Reorder fields; add password section heading + `<hr>` |
| `pipes/account/forms.py` | Reorder field declarations to match: `first_name`, `last_name`, `email`, `organization`, `password1`, `password2` |
| `pipes/account/tests.py` | Update field-order test: flip `test_register_page_email_field_appears_before_first_name` to `test_register_page_first_name_appears_before_email`; add test that password section heading is present |

---

## Testing

- `test_register_page_first_name_appears_before_email` — `first_name` input appears before `email` input in DOM
- `test_register_page_has_password_section_heading` — response contains `"Password"` heading text before `id_password1`
- All existing form validity and template smoke tests continue to pass
