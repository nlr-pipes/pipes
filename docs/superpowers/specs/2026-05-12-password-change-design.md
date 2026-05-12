---
title: Password Change Feature
date: 2026-05-12
status: approved
---

# Password Change Feature

## Overview

Complete the stubbed-out password change page at `/account/password-change/` so authenticated users can update their Django account password from within the account section.

## Scope

- Django auth users only. Cognito backend is out of scope.
- Stay on the password change page after success; display a flash success message.
- No redirect away from the page.

## Architecture

### View — `pipes/account/views/PasswordChangeView.py`

Subclass `django.contrib.auth.views.PasswordChangeView` (replacing the current `TemplateView` stub).

Key points:
- Add `LoginRequiredMixin` to guard unauthenticated access.
- Set `template_name = 'password-change.html'`.
- Set `success_url = reverse_lazy('account_password_change')` so the user stays on the same page.
- Override `form_valid` to call `messages.success(self.request, ...)` before returning `super().form_valid(form)`. The parent handles `update_session_auth_hash` (keeps the user logged in after the password change).
- Override `get_context_data` to inject sidebar config keys matching `AccountView`: `right_sidebar_toggle_icon_hidden=True`, `right_sidebar_expanded=False`.

Django's built-in `PasswordChangeForm` (used automatically by the parent class) validates:
1. Current password is correct.
2. New password passes Django's password validators.
3. New password and confirmation match.

### Template — `pipes/account/templates/password-change.html`

Follows the card layout established in `account-detail.html`.

Structure:
```
{% extends "base.html" %}
{% block left_sidebar %} → include account-left-sidebar.html
{% block content %}
  .container.mt-5
    success message block (if messages present)
    .card.border-0.shadow-sm
      .card-header  → fa-lock icon + "Change Password"
      .card-body
        <form method="post">
          {% csrf_token %}
          Current Password field (old_password)
          New Password field (new_password1)
          Confirm New Password field (new_password2)
          [Submit button — green, full-width, "Update Password"]
        </form>
```

Field rendering:
- Each field uses `form-control` with `is-invalid` class when `form.<field>.errors` is truthy.
- `.invalid-feedback` div below each input renders `form.<field>.errors|join:" "`.
- Non-field errors (e.g. wrong current password) rendered at the top of the form.

Success message:
- Rendered above the card using Bootstrap alert with `#7DA544` background and white text.
- Uses Django's `messages` framework iterated in the template.

Submit button:
- `style="background-color: #7DA544; color: white;"` — matches the project's green CTA convention.

## URL

Already wired in `pipes/account/urls.py`:
```python
path("account/password-change/", PasswordChangeView.as_view(), name="account_password_change"),
```

No URL changes needed.

## Left Sidebar Nav

Already present in `account-left-sidebar.html` with active-state highlighting. No changes needed.

## Error Handling

- Wrong current password: Django's `PasswordChangeForm` adds a field error on `old_password`; rendered inline.
- Password mismatch: field error on `new_password2`; rendered inline.
- Password fails validators (too short, too common, etc.): field error on `new_password1`; rendered inline.

## Testing

Manual verification:
1. Log in, navigate to `/account/password-change/`.
2. Submit with wrong current password — inline error appears.
3. Submit with mismatched new passwords — inline error appears.
4. Submit valid current password + valid new password — success message appears, user remains logged in, old password no longer works.
