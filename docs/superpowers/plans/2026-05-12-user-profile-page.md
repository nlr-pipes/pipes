# User Profile Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the minimal stub profile page with a polished, card-based layout that surfaces the user's full information (name, email, organization, account metadata) using the project's Bootstrap 5 / PIPES design system.

**Architecture:** The view (`AccountView`) passes the logged-in `user` and their `UserProfile` (with organization) to the template. The template renders two Bootstrap cards — one for personal info (read-only display) and one for account metadata — inside the existing three-column layout. No new models, no new URLs; only the template and view context change.

**Tech Stack:** Django 4.x, Bootstrap 5, Font Awesome, Django templates, `pipes.accounts.models.UserProfile`

---

## File Map

| File | Action | What changes |
|------|--------|-------------|
| `pipes/account/templates/account-detail.html` | Modify | Full rewrite — card-based profile layout |
| `pipes/account/views/AccountView.py` | Modify | Pass `profile` and `organization` into context |
| `pipes/account/tests.py` | Modify | Add `AccountViewTest` class for profile page rendering |

---

### Task 1: Add AccountView tests (red)

**Files:**
- Modify: `pipes/account/tests.py`

The current test file has no tests for the `AccountView` profile page at all. Write the failing tests first.

- [ ] **Step 1: Open the test file and append the new test class**

Add the following class at the bottom of `pipes/account/tests.py`:

```python
class AccountViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="profile@example.com",
            email="profile@example.com",
            password="StrongPass1!",
            first_name="Alice",
            last_name="Smith",
            is_active=True,
        )
        org = Organization.objects.create(name="NLR Energy")
        UserProfile.objects.create(user=self.user, organization=org)
        self.client.login(username="profile@example.com", password="StrongPass1!")

    def test_profile_page_returns_200(self):
        response = self.client.get(reverse("account_detail"))
        self.assertEqual(response.status_code, 200)

    def test_profile_page_shows_full_name(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "Alice Smith")

    def test_profile_page_shows_email(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "profile@example.com")

    def test_profile_page_shows_organization_name(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "NLR Energy")

    def test_profile_page_shows_username(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "profile@example.com")

    def test_profile_page_context_has_profile(self):
        response = self.client.get(reverse("account_detail"))
        self.assertIn("profile", response.context)

    def test_profile_page_context_has_organization(self):
        response = self.client.get(reverse("account_detail"))
        self.assertIn("organization", response.context)
        self.assertEqual(response.context["organization"].name, "NLR Energy")

    def test_profile_page_redirects_unauthenticated_user(self):
        self.client.logout()
        response = self.client.get(reverse("account_detail"))
        self.assertEqual(response.status_code, 302)
```

- [ ] **Step 2: Run the tests to confirm they fail**

```bash
python manage.py test pipes.accounts.AccountViewTest --settings pipes.settings.local -v 2
```

Expected: Several FAILs / ERRORs. `test_profile_page_context_has_profile` and `test_profile_page_context_has_organization` will fail because the view doesn't inject those context keys yet. `test_profile_page_shows_organization_name` will fail because the template doesn't render it.

---

### Task 2: Update AccountView to inject profile context

**Files:**
- Modify: `pipes/account/views/AccountView.py`

The view must pass `profile` (the `UserProfile` instance) and `organization` (the related `Organization`, which may be `None`) into the template context. It must also require login.

- [ ] **Step 1: Rewrite `AccountView`**

Replace the entire contents of `pipes/account/views/AccountView.py` with:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class AccountView(LoginRequiredMixin, TemplateView):
    template_name = 'account-detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False

        profile = getattr(self.request.user, 'account', None)
        context['profile'] = profile
        context['organization'] = profile.organization if profile else None

        return context
```

Note: `UserProfile` uses `related_name='account'` on its `user` FK, so `user.profile` is the `UserProfile` instance. The `getattr` guard handles the edge case of a user without a profile (e.g., superusers created directly in Django admin).

- [ ] **Step 2: Run the context tests to confirm they now pass**

```bash
python manage.py test pipes.accounts.AccountViewTest.test_profile_page_context_has_profile pipes.accounts.AccountViewTest.test_profile_page_context_has_organization pipes.accounts.AccountViewTest.test_profile_page_redirects_unauthenticated_user --settings pipes.settings.local -v 2
```

Expected: PASS for all three.

- [ ] **Step 3: Commit**

```bash
git add pipes/account/views/AccountView.py pipes/account/tests.py
git commit -m "feat: inject profile and organization into AccountView context; add LoginRequiredMixin"
```

---

### Task 3: Rewrite the profile template

**Files:**
- Modify: `pipes/account/templates/account-detail.html`

Replace the stub with a two-card layout. Card 1: "Personal Information" (name, email, organization). Card 2: "Account Details" (username, member since, account status). Uses PIPES color palette and Bootstrap 5 cards. No edit functionality — read-only display only.

- [ ] **Step 1: Replace `account-detail.html` entirely**

```html
{% extends "base.html" %}

{% block title %}Profile | PIPES{% endblock title %}

{% block left_sidebar %}
  {% include "account-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container">
  <div class="d-flex align-items-center mb-4">
    <div class="rounded-circle d-flex align-items-center justify-content-center me-3"
         style="width:56px;height:56px;background-color:#0079C2;flex-shrink:0;">
      <span class="fw-bold text-white fs-4">
        {{ user.first_name|first|upper }}{{ user.last_name|first|upper }}
      </span>
    </div>
    <div>
      <h2 class="mb-0">{{ user.get_full_name }}</h2>
      <small class="text-muted">{{ user.email }}</small>
    </div>
  </div>

  <div class="row g-4">

    <div class="col-12 col-lg-6">
      <div class="card border-0 shadow-sm h-100">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold">
            <i class="fa-solid fa-user me-2" style="color:#0079C2;"></i>Personal Information
          </h6>
        </div>
        <div class="card-body">
          <dl class="mb-0">
            <dt class="text-muted small mb-1">First Name</dt>
            <dd class="mb-3">{{ user.first_name|default:"—" }}</dd>

            <dt class="text-muted small mb-1">Last Name</dt>
            <dd class="mb-3">{{ user.last_name|default:"—" }}</dd>

            <dt class="text-muted small mb-1">Email</dt>
            <dd class="mb-3">{{ user.email }}</dd>

            <dt class="text-muted small mb-1">Organization</dt>
            <dd class="mb-0">
              {% if organization %}
                {{ organization.name }}
              {% else %}
                <span class="text-muted">—</span>
              {% endif %}
            </dd>
          </dl>
        </div>
      </div>
    </div>

    <div class="col-12 col-lg-6">
      <div class="card border-0 shadow-sm h-100">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold">
            <i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Account Details
          </h6>
        </div>
        <div class="card-body">
          <dl class="mb-0">
            <dt class="text-muted small mb-1">Username</dt>
            <dd class="mb-3">{{ user.username }}</dd>

            <dt class="text-muted small mb-1">Member Since</dt>
            <dd class="mb-3">{{ user.date_joined|date:"F j, Y" }}</dd>

            <dt class="text-muted small mb-1">Status</dt>
            <dd class="mb-0">
              {% if user.is_active %}
                <span class="badge" style="background-color:#7DA544;">Active</span>
              {% else %}
                <span class="badge bg-secondary">Inactive</span>
              {% endif %}
            </dd>
          </dl>
        </div>
      </div>
    </div>

  </div>
</div>
{% endblock content %}
```

- [ ] **Step 2: Run the full AccountViewTest suite**

```bash
python manage.py test pipes.accounts.AccountViewTest --settings pipes.settings.local -v 2
```

Expected: All 8 tests PASS.

- [ ] **Step 3: Run the full account test suite to check for regressions**

```bash
python manage.py test pipes.accounts --settings pipes.settings.local -v 2
```

Expected: All tests PASS.

- [ ] **Step 4: Commit**

```bash
git add pipes/account/templates/account-detail.html
git commit -m "feat: rewrite user profile page — card layout with personal info and account details"
```

---

### Task 4: Verify in the browser

- [ ] **Step 1: Start the dev server (if not already running)**

```bash
python manage.py runserver --settings pipes.settings.local
```

- [ ] **Step 2: Navigate to the profile page**

Open `http://localhost:8000/account/` while logged in. Verify:
- Avatar circle with initials appears in the PIPES blue (#0079C2).
- Full name and email appear next to the avatar.
- "Personal Information" card shows first name, last name, email, and organization.
- "Account Details" card shows username, member-since date, and an "Active" green badge.
- Page uses `.container` for correct max-width inside the main content area.
- Left sidebar shows the Account nav with "Profile" active.

- [ ] **Step 3: Test the unauthenticated redirect**

Open `http://localhost:8000/account/` in an incognito window (not logged in). Confirm redirect to the login page.

- [ ] **Step 4: Test a user without a profile (superuser edge case)**

In the Django shell:
```bash
python manage.py shell --settings pipes.settings.local
```
```python
from django.contrib.auth.models import User
u = User.objects.create_superuser("admin2@example.com", "admin2@example.com", "StrongPass1!")
```
Log in as `admin2@example.com` and navigate to `/account/`. Confirm the organization field shows "—" instead of crashing.
