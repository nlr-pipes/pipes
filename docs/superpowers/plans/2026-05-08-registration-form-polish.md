# Registration Form Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Three small polish improvements to the registration form: rename NREL → NLR throughout source files, add required-field `*` indicators to all 6 form labels, and reorder fields so Email appears before First Name / Last Name.

**Architecture:** All changes are cosmetic or ordering-only. `forms.py` field declaration order controls HTML tab order; `register.html` controls visual order. Tests that reference `"NREL"` strings must be updated to `"NLR"` so they stay green. No model changes, no migrations.

**Tech Stack:** Django 5.x, Bootstrap 5 template, `pipes/accounts` app.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/account/forms.py` | Reorder field declarations (email first) |
| Modify | `pipes/account/templates/register.html` | Reorder fields; add `*` to all 6 labels; NLR placeholder |
| Modify | `pipes/account/tests.py` | Replace `"NREL"` → `"NLR"` |
| Modify | `pipes/base/templates/base.html` | Replace `"NREL"` → `"NLR"` in aria-label |
| Modify | `docs/superpowers/specs/2026-05-08-registration-improvement-design.md` | Replace example `"NREL"` → `"NLR"` |

---

### Task 1: Rename NREL → NLR

**Files:**
- Modify: `pipes/account/tests.py`
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/base/templates/base.html`
- Modify: `docs/superpowers/specs/2026-05-08-registration-improvement-design.md`

- [x] **Step 1.1: Write failing test for NLR placeholder**

Add to `RegisterTemplateTest` in `pipes/account/tests.py`:

```python
def test_register_page_organization_placeholder_says_nlr(self):
    response = self.client.get(reverse("account_register"))
    self.assertContains(response, 'placeholder="e.g. NLR"')
    self.assertNotContains(response, 'placeholder="e.g. NREL"')
```

- [x] **Step 1.2: Run test — expect FAIL**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_organization_placeholder_says_nlr --settings pipes.settings.local -v 2"
```

Expected: `AssertionError: Response should not contain 'placeholder="e.g. NREL"'` (or contains NREL).

- [x] **Step 1.3: Replace NREL → NLR in register.html placeholder**

In `pipes/account/templates/register.html`, change:

```html
placeholder="e.g. NREL"
```

to:

```html
placeholder="e.g. NLR"
```

- [x] **Step 1.4: Replace NREL → NLR in tests.py**

In `pipes/account/tests.py`, replace all occurrences of `"NREL"` with `"NLR"` in the `_valid_data` helpers and any other test data strings.

- [x] **Step 1.5: Replace NREL → NLR in base.html aria-label**

In `pipes/base/templates/base.html`, find the YouTube `aria-label` containing `NREL` and update it to `NLR`. (Do not change the URL itself — external URLs are not under our control.)

- [x] **Step 1.6: Replace NREL → NLR in spec doc**

In `docs/superpowers/specs/2026-05-08-registration-improvement-design.md`, replace example text `"NREL"` → `"NLR"`.

- [x] **Step 1.7: Run account tests — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK`.

- [x] **Step 1.8: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py pipes/base/templates/base.html docs/superpowers/specs/2026-05-08-registration-improvement-design.md
git commit -m "chore: rename NREL to NLR in source files"
```

---

### Task 2: Add required-field asterisks to all form labels

**Files:**
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/account/tests.py`

- [x] **Step 2.1: Write failing test for required indicators**

Add to `RegisterTemplateTest` in `pipes/account/tests.py`:

```python
def test_register_page_all_labels_have_required_indicator(self):
    response = self.client.get(reverse("account_register"))
    content = response.content.decode()
    for field in ["first_name", "last_name", "email", "organization", "password1", "password2"]:
        label_pos = content.index(f'id="id_{field}"')
        snippet = content[:label_pos]
        self.assertIn('*', snippet, f"No required indicator found for {field}")
```

- [x] **Step 2.2: Run test — expect FAIL**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_all_labels_have_required_indicator --settings pipes.settings.local -v 2"
```

Expected: `AssertionError: No required indicator found for email` (or whichever field is missing the `*`).

- [x] **Step 2.3: Add `*` span to all 6 labels in register.html**

For each field label, add `<span class="text-danger">*</span>` after the label text. Example for each label:

```html
<label for="id_email" class="form-label">Email <span class="text-danger">*</span></label>
<label for="id_first_name" class="form-label">First Name <span class="text-danger">*</span></label>
<label for="id_last_name" class="form-label">Last Name <span class="text-danger">*</span></label>
<label for="id_organization" class="form-label">Organization <span class="text-danger">*</span></label>
<label for="id_password1" class="form-label">Password <span class="text-danger">*</span></label>
<label for="id_password2" class="form-label">Confirm Password <span class="text-danger">*</span></label>
```

- [x] **Step 2.4: Run test — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_all_labels_have_required_indicator --settings pipes.settings.local -v 2"
```

Expected: `OK`.

- [x] **Step 2.5: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: add required field indicators to register form labels"
```

---

### Task 3: Reorder fields — Email first, then First Name / Last Name

**Files:**
- Modify: `pipes/account/forms.py`
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/account/tests.py`

- [x] **Step 3.1: Write failing test for field order**

Add to `RegisterTemplateTest` in `pipes/account/tests.py`:

```python
def test_register_page_email_field_appears_before_first_name(self):
    response = self.client.get(reverse("account_register"))
    content = response.content.decode()
    self.assertLess(content.index('name="email"'), content.index('name="first_name"'))
```

- [x] **Step 3.2: Run test — expect FAIL**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_email_field_appears_before_first_name --settings pipes.settings.local -v 2"
```

Expected: `AssertionError` because first_name appears before email in the current template.

- [x] **Step 3.3: Reorder field declarations in forms.py**

Update `pipes/account/forms.py` to declare `email` before `first_name` and `last_name`:

```python
class RegistrationForm(forms.Form):
    email = forms.EmailField(max_length=150, label="Email")
    first_name = forms.CharField(max_length=150, label="First Name")
    last_name = forms.CharField(max_length=150, label="Last Name")
    organization = forms.CharField(max_length=256, label="Organization")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")
```

- [x] **Step 3.4: Reorder fields in register.html**

Update `pipes/account/templates/register.html` so the visual field order is:
1. Email (full width)
2. First Name + Last Name (side-by-side, Bootstrap `row` with two `col-6` columns)
3. Organization (full width)
4. Password (full width)
5. Confirm Password (full width)

Full updated template:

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

- [x] **Step 3.5: Run full account test suite — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK` — all tests pass.

- [x] **Step 3.6: Commit**

```bash
git add pipes/account/forms.py pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: reorder register form — email first, then name fields"
```
