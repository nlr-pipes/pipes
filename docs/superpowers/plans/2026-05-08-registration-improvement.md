# Registration Improvement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Extend the registration form to collect first name, last name, and organization; persist them via `UserProfile` linked to a case-insensitive-matched `Organization`.

**Architecture:** Add four new fields to `RegistrationForm`. The `save()` method creates `User` (with `first_name`/`last_name`), then does a case-insensitive `get_or_create` on `Organization`, then creates `UserProfile` — all inside `transaction.atomic()` so a partial failure never leaves an orphaned `User`. The template adds the new inputs; `RegisterView` needs no changes.

**Tech Stack:** Django 5.x, `pipes/accounts` app, Bootstrap 5 template, `pipes/account/models.py` (`UserProfile`, `Organization`).

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/account/forms.py` | Add fields, update `save()` |
| Modify | `pipes/account/templates/register.html` | Add new inputs in correct order |
| Modify | `pipes/account/tests.py` | Add tests for new behavior |

---

### Task 1: Add new fields to RegistrationForm

**Files:**
- Modify: `pipes/account/forms.py`
- Modify: `pipes/account/tests.py`

- [x] **Step 1.1: Write failing tests for new required fields**

Add to `pipes/account/tests.py`, inside `RegistrationFormTest`. First update `_valid_data` to include all new fields:

```python
def _valid_data(self, email="new@example.com"):
    return {
        "first_name": "Alice",
        "last_name": "Smith",
        "email": email,
        "organization": "NLR",
        "password1": "StrongPass1!",
        "password2": "StrongPass1!",
    }
```

Then add these test methods:

```python
def test_valid_form_saves_user_with_name_and_profile(self):
    form = RegistrationForm(data=self._valid_data())
    self.assertTrue(form.is_valid(), form.errors)
    user = form.save()
    self.assertEqual(user.first_name, "Alice")
    self.assertEqual(user.last_name, "Smith")
    profile = UserProfile.objects.get(user=user)
    self.assertEqual(profile.organization.name, "NLR")

def test_valid_form_matches_existing_organization_case_insensitive(self):
    org = Organization.objects.create(name="NLR")
    form = RegistrationForm(data=self._valid_data())
    self.assertTrue(form.is_valid(), form.errors)
    user = form.save()
    profile = UserProfile.objects.get(user=user)
    self.assertEqual(profile.organization.pk, org.pk)
    self.assertEqual(Organization.objects.filter(name__iexact="nlr").count(), 1)

def test_first_name_required(self):
    data = self._valid_data()
    data["first_name"] = ""
    form = RegistrationForm(data=data)
    self.assertFalse(form.is_valid())
    self.assertIn("first_name", form.errors)

def test_last_name_required(self):
    data = self._valid_data()
    data["last_name"] = ""
    form = RegistrationForm(data=data)
    self.assertFalse(form.is_valid())
    self.assertIn("last_name", form.errors)

def test_organization_required(self):
    data = self._valid_data()
    data["organization"] = ""
    form = RegistrationForm(data=data)
    self.assertFalse(form.is_valid())
    self.assertIn("organization", form.errors)
```

Also add to the import line at the top of `tests.py`:

```python
from pipes.accounts.models import Organization, UserProfile
```

- [x] **Step 1.2: Run tests — expect FAIL**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.RegistrationFormTest --settings pipes.settings.local -v 2
```

Expected: failures on `test_valid_form_saves_user_with_name_and_profile`, `test_first_name_required`, `test_last_name_required`, `test_organization_required` (fields don't exist yet).

- [x] **Step 1.3: Update `pipes/account/forms.py`**

Replace the entire file:

```python
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from pipes.accounts.models import Organization, UserProfile


class RegistrationForm(forms.Form):
    email = forms.EmailField(max_length=150, label="Email")
    first_name = forms.CharField(max_length=150, label="First Name")
    last_name = forms.CharField(max_length=150, label="Last Name")
    organization = forms.CharField(max_length=256, label="Organization")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")

    def clean_organization(self):
        return self.cleaned_data["organization"].strip()

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean_password1(self):
        password = self.cleaned_data.get("password1")
        validate_password(password)
        return password

    def clean_password2(self):
        p1 = self.cleaned_data.get("password1")
        p2 = self.cleaned_data.get("password2")
        if p1 and p2 and p1 != p2:
            raise ValidationError("The two passwords do not match.")
        return p2

    @transaction.atomic
    def save(self):
        email = self.cleaned_data["email"]
        password = self.cleaned_data["password1"]
        org_name = self.cleaned_data["organization"]
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            is_active=False,
        )
        org, _ = Organization.objects.get_or_create(
            name__iexact=org_name,
            defaults={"name": org_name},
        )
        UserProfile.objects.create(user=user, organization=org)
        return user
```

- [x] **Step 1.4: Run tests — expect PASS**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.RegistrationFormTest --settings pipes.settings.local -v 2
```

Expected: `OK` — all `RegistrationFormTest` tests pass.

- [x] **Step 1.5: Commit**

```bash
git add pipes/account/forms.py pipes/account/tests.py
git commit -m "feat: add first_name, last_name, organization to RegistrationForm"
```

---

### Task 2: Update register.html template

**Files:**
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/account/tests.py`

- [x] **Step 2.1: Write failing template test**

Add to `RegisterTemplateTest` in `pipes/account/tests.py`:

```python
def test_register_page_has_first_name_last_name_organization_inputs(self):
    response = self.client.get(reverse("account_register"))
    self.assertContains(response, 'name="first_name"')
    self.assertContains(response, 'name="last_name"')
    self.assertContains(response, 'name="organization"')
```

- [x] **Step 2.2: Run test — expect FAIL**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_has_first_name_last_name_organization_inputs --settings pipes.settings.local -v 2
```

Expected: `AssertionError: Couldn't find 'name="first_name"'`.

- [x] **Step 2.3: Update `pipes/account/templates/register.html`**

Replace the entire file:

```html
{% extends "base.html" %}

{% block title %}Register | PIPES{% endblock title %}

{% block content %}
<div class="container content">
  <div class="row justify-content-center">
    <div class="col-md-8 col-lg-6">
      <div class="card mt-5 border-0">
        <div class="card-header bg-transparent border-0 text-center">
          <h3 class="mb-0">Create an Account</h3>
        </div>
        <div class="card-body">
          {% if messages %}
            {% for message in messages %}
              <div class="alert alert-{{ message.tags }}" role="alert">{{ message }}</div>
            {% endfor %}
          {% endif %}
          <form method="post">
            {% csrf_token %}
            <div class="mb-3">
              <label for="id_email" class="form-label">Email <span class="text-danger">*</span></label>
              <input type="email" class="form-control{% if form.email.errors %} is-invalid{% endif %}"
                     id="id_email" name="email"
                     value="{{ form.email.value|default_if_none:'' }}" required maxlength="150" />
              {% if form.email.errors %}
                <div class="invalid-feedback">{{ form.email.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="row mb-3">
              <div class="col-6">
                <label for="id_first_name" class="form-label">First Name <span class="text-danger">*</span></label>
                <input type="text" class="form-control{% if form.first_name.errors %} is-invalid{% endif %}"
                       id="id_first_name" name="first_name"
                       value="{{ form.first_name.value|default_if_none:'' }}" required maxlength="150" />
                {% if form.first_name.errors %}
                  <div class="invalid-feedback">{{ form.first_name.errors|join:" " }}</div>
                {% endif %}
              </div>
              <div class="col-6">
                <label for="id_last_name" class="form-label">Last Name <span class="text-danger">*</span></label>
                <input type="text" class="form-control{% if form.last_name.errors %} is-invalid{% endif %}"
                       id="id_last_name" name="last_name"
                       value="{{ form.last_name.value|default_if_none:'' }}" required maxlength="150" />
                {% if form.last_name.errors %}
                  <div class="invalid-feedback">{{ form.last_name.errors|join:" " }}</div>
                {% endif %}
              </div>
            </div>
            <div class="mb-3">
              <label for="id_organization" class="form-label">Organization <span class="text-danger">*</span></label>
              <input type="text" class="form-control{% if form.organization.errors %} is-invalid{% endif %}"
                     id="id_organization" name="organization"
                     value="{{ form.organization.value|default_if_none:'' }}"
                     placeholder="e.g. NLR" required maxlength="256" />
              {% if form.organization.errors %}
                <div class="invalid-feedback">{{ form.organization.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_password1" class="form-label">Password <span class="text-danger">*</span></label>
              <input type="password" class="form-control{% if form.password1.errors %} is-invalid{% endif %}"
                     id="id_password1" name="password1" required />
              {% if form.password1.errors %}
                <div class="invalid-feedback">{{ form.password1.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_password2" class="form-label">Confirm Password <span class="text-danger">*</span></label>
              <input type="password" class="form-control{% if form.password2.errors %} is-invalid{% endif %}"
                     id="id_password2" name="password2" required />
              {% if form.password2.errors %}
                <div class="invalid-feedback">{{ form.password2.errors|join:" " }}</div>
              {% endif %}
            </div>
            <button type="submit" class="btn w-100" style="background-color: #7DA544; color: white;">
              Register
            </button>
          </form>
          <div class="text-center mt-3">
            <small>Already have an account? <a href="{% url 'account_login' %}">Log in</a></small>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
{% endblock content %}
```

- [x] **Step 2.4: Update existing `RegisterViewTest` POST data**

The `test_post_valid_data_creates_inactive_user_and_sends_email` and `test_post_duplicate_email_shows_form_error` tests POST without the new required fields — update them to include all fields:

```python
# In test_post_valid_data_creates_inactive_user_and_sends_email:
response = self.client.post(
    reverse("account_register"),
    {
        "first_name": "Alice",
        "last_name": "Smith",
        "email": "newuser@example.com",
        "organization": "NLR",
        "password1": "StrongPass1!",
        "password2": "StrongPass1!",
    },
)

# In test_post_duplicate_email_shows_form_error:
response = self.client.post(
    reverse("account_register"),
    {
        "first_name": "Alice",
        "last_name": "Smith",
        "email": "dup@example.com",
        "organization": "NLR",
        "password1": "StrongPass1!",
        "password2": "StrongPass1!",
    },
)
```

- [x] **Step 2.5: Run full account test suite — expect PASS**

```bash
docker compose exec app python manage.py test pipes.accounts --settings pipes.settings.local -v 2
```

Expected: `OK` — all tests pass.

- [x] **Step 2.6: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: update register.html with first_name, last_name, organization fields"
```
