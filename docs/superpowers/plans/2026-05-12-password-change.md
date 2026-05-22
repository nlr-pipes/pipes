# Password Change Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stubbed-out password change page with a fully functional form that lets authenticated Django users update their password and stay logged in.

**Architecture:** Subclass Django's built-in `PasswordChangeView` (which ships `PasswordChangeForm` and calls `update_session_auth_hash` to keep the user session alive). Override `form_valid` to emit a `messages.success` flash, set `success_url` back to the same page, and add sidebar context. Rewrite the template to match the project's card layout.

**Tech Stack:** Django 4.x, `django.contrib.auth.views.PasswordChangeView`, Django messages framework, Bootstrap 5, Font Awesome, Django `TestCase`.

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/account/views/PasswordChangeView.py` |
| Modify | `pipes/account/templates/password-change.html` |
| Modify | `pipes/account/tests.py` (add `PasswordChangeViewTest` class) |

No migrations, no new models, no URL changes needed.

---

### Task 1: Write failing tests for the password change view

**Files:**
- Modify: `pipes/account/tests.py`

- [ ] **Step 1: Add the `PasswordChangeViewTest` class to `pipes/account/tests.py`**

Append this class at the bottom of the file (after the last class `AccountViewTest`):

```python
class PasswordChangeViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="changer@example.com",
            email="changer@example.com",
            password="OldPass1!",
            is_active=True,
        )
        self.client.login(username="changer@example.com", password="OldPass1!")

    def test_password_change_page_returns_200(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_user_is_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 302)

    def test_valid_password_change_stays_on_page(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertRedirects(response, reverse("account_password_change"))

    def test_valid_password_change_updates_password(self):
        self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewPass2@"))

    def test_valid_password_change_keeps_user_logged_in(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        # Follow the redirect and confirm the user is still authenticated
        follow_response = self.client.get(reverse("account_password_change"))
        self.assertEqual(follow_response.status_code, 200)
        self.assertTrue(follow_response.wsgi_request.user.is_authenticated)

    def test_wrong_old_password_shows_form_error(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "WrongOldPass!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "old_password",
            "Your old password was entered incorrectly. Please enter it again.",
        )

    def test_mismatched_new_passwords_show_form_error(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "DifferentPass3#",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "new_password2",
            "The two password fields didn't match.",
        )

    def test_success_message_appears_after_change(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
            follow=True,
        )
        messages = list(response.context["messages"])
        self.assertTrue(any("success" in str(m.tags) for m in messages))

    def test_password_change_page_has_old_password_field(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertContains(response, 'name="old_password"')

    def test_password_change_page_has_new_password_fields(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertContains(response, 'name="new_password1"')
        self.assertContains(response, 'name="new_password2"')
```

- [ ] **Step 2: Run the tests to confirm they fail**

```bash
python manage.py test pipes.accounts.tests.PasswordChangeViewTest --settings pipes.settings.local -v 2
```

Expected: most tests FAIL — the view is a `TemplateView` stub with no form handling.

---

### Task 2: Implement the PasswordChangeView

**Files:**
- Modify: `pipes/account/views/PasswordChangeView.py`

- [ ] **Step 1: Replace the stub with the working view**

Replace the entire contents of `pipes/account/views/PasswordChangeView.py` with:

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import PasswordChangeView as DjangoPasswordChangeView
from django.urls import reverse_lazy


class PasswordChangeView(LoginRequiredMixin, DjangoPasswordChangeView):
    template_name = 'password-change.html'
    success_url = reverse_lazy('account_password_change')

    def form_valid(self, form):
        messages.success(self.request, 'Your password has been updated successfully.')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False
        return context
```

- [ ] **Step 2: Run the view tests (excluding template tests)**

```bash
python manage.py test pipes.accounts.tests.PasswordChangeViewTest --settings pipes.settings.local -v 2
```

Expected: all tests pass except `test_password_change_page_has_old_password_field` and `test_password_change_page_has_new_password_fields` (template not yet updated — those will pass after Task 3).

- [ ] **Step 3: Commit**

```bash
git add pipes/account/views/PasswordChangeView.py pipes/account/tests.py
git commit -m "feat: implement PasswordChangeView with LoginRequiredMixin and success message"
```

---

### Task 3: Rewrite the password-change template

**Files:**
- Modify: `pipes/account/templates/password-change.html`

- [ ] **Step 1: Replace the template**

Replace the entire contents of `pipes/account/templates/password-change.html` with:

```html
{% extends "base.html" %}

{% block title %}Change Password | PIPES{% endblock title %}

{% block left_sidebar %}
  {% include "account-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container mt-5">

  {% if messages %}
    {% for message in messages %}
      <div class="alert" style="background-color:#7DA544;color:white;border:none;" role="alert">
        {{ message }}
      </div>
    {% endfor %}
  {% endif %}

  <div class="card border-0 shadow-sm">
    <div class="card-header bg-transparent border-bottom">
      <h6 class="mb-0 fw-semibold">
        <i class="fa-solid fa-lock me-2" style="color:#0079C2;"></i>Change Password
      </h6>
    </div>
    <div class="card-body">
      {% if form.non_field_errors %}
        <div class="alert alert-danger" role="alert">
          {{ form.non_field_errors|join:" " }}
        </div>
      {% endif %}

      <form method="post">
        {% csrf_token %}

        <div class="mb-3">
          <label for="id_old_password" class="form-label">
            Current Password <span class="text-danger">*</span>
          </label>
          <input type="password"
                 class="form-control{% if form.old_password.errors %} is-invalid{% endif %}"
                 id="id_old_password"
                 name="old_password"
                 required />
          {% if form.old_password.errors %}
            <div class="invalid-feedback">{{ form.old_password.errors|join:" " }}</div>
          {% endif %}
        </div>

        <div class="mb-3">
          <label for="id_new_password1" class="form-label">
            New Password <span class="text-danger">*</span>
          </label>
          <input type="password"
                 class="form-control{% if form.new_password1.errors %} is-invalid{% endif %}"
                 id="id_new_password1"
                 name="new_password1"
                 required />
          {% if form.new_password1.errors %}
            <div class="invalid-feedback">{{ form.new_password1.errors|join:" " }}</div>
          {% endif %}
        </div>

        <div class="mb-3">
          <label for="id_new_password2" class="form-label">
            Confirm New Password <span class="text-danger">*</span>
          </label>
          <input type="password"
                 class="form-control{% if form.new_password2.errors %} is-invalid{% endif %}"
                 id="id_new_password2"
                 name="new_password2"
                 required />
          {% if form.new_password2.errors %}
            <div class="invalid-feedback">{{ form.new_password2.errors|join:" " }}</div>
          {% endif %}
        </div>

        <button type="submit" class="btn w-100 mt-2" style="background-color:#7DA544;color:white;">
          Update Password
        </button>
      </form>
    </div>
  </div>
</div>
{% endblock content %}
```

- [ ] **Step 2: Run the full test suite for the account app**

```bash
python manage.py test pipes.accounts --settings pipes.settings.local -v 2
```

Expected: all tests pass, including the two template content tests.

- [ ] **Step 3: Commit**

```bash
git add pipes/account/templates/password-change.html
git commit -m "feat: rewrite password-change template — card layout with inline field errors and success message"
```

---

## Verification Checklist

After all tasks are complete, manually verify in the browser:

1. Navigate to `/account/password-change/` while logged out — should redirect to login.
2. Log in and navigate to `/account/password-change/` — form renders with three fields.
3. Submit with wrong current password — inline error under "Current Password".
4. Submit with mismatched new passwords — inline error under "Confirm New Password".
5. Submit valid current + valid new password × 2 — green success banner appears, user remains logged in, old password no longer works.
