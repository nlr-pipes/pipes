# Registration Form Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reorganize the registration form into two groups — personal info (first name, last name, email, organization) followed by a labelled "Password" section — for a cleaner, more professional layout.

**Architecture:** Two file changes only: reorder field declarations in `forms.py` (controls tab order) and reorder + add a section heading in `register.html` (controls visual order). One existing test is renamed/flipped; one new test checks the heading is present.

**Tech Stack:** Django 5.x, Bootstrap 5 template, `pipes/accounts` app.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/account/forms.py` | Reorder field declarations: `first_name`, `last_name`, `email`, `organization`, `password1`, `password2` |
| Modify | `pipes/account/templates/register.html` | Reorder fields; add password section heading + `<hr>` |
| Modify | `pipes/account/tests.py` | Rename flipped field-order test; add password heading test |

---

### Task 1: Reorder `forms.py` field declarations

**Files:**
- Modify: `pipes/account/forms.py`

The order of field declarations in a Django `forms.Form` controls the tab order in the browser. Current order is `email`, `first_name`, `last_name`, `organization`, `password1`, `password2`. Target order is `first_name`, `last_name`, `email`, `organization`, `password1`, `password2`.

- [ ] **Step 1.1: Update field declaration order in `pipes/account/forms.py`**

Replace the field block (lines 11–16) with:

```python
class RegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=150, label="First Name")
    last_name = forms.CharField(max_length=150, label="Last Name")
    email = forms.EmailField(max_length=150, label="Email")
    organization = forms.CharField(max_length=256, label="Organization")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")
```

All `clean_*` methods and `save()` are unchanged.

- [ ] **Step 1.2: Commit**

```bash
git add pipes/account/forms.py
git commit -m "feat: reorder RegistrationForm fields — name first, then email"
```

---

### Task 2: Update `register.html` — reorder fields and add password section heading

**Files:**
- Modify: `pipes/account/templates/register.html`

- [ ] **Step 2.1: Write failing tests**

In `pipes/account/tests.py`, inside `RegisterTemplateTest`:

**Rename** the existing `test_register_page_email_field_appears_before_first_name` method to `test_register_page_first_name_appears_before_email` and flip the assertion:

```python
def test_register_page_first_name_appears_before_email(self):
    response = self.client.get(reverse("account_register"))
    content = response.content.decode()
    self.assertLess(content.index('name="first_name"'), content.index('name="email"'))
```

**Add** a new test for the password section heading:

```python
def test_register_page_has_password_section_heading(self):
    response = self.client.get(reverse("account_register"))
    content = response.content.decode()
    password_heading_pos = content.index("Password")
    password_input_pos = content.index('id="id_password1"')
    self.assertLess(password_heading_pos, password_input_pos)
```

- [ ] **Step 2.2: Run tests — expect FAIL**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_first_name_appears_before_email pipes.accounts.tests.RegisterTemplateTest.test_register_page_has_password_section_heading --settings pipes.settings.local -v 2"
```

Expected: both fail — `first_name` still appears after `email` in the template, and no password heading exists yet.

- [ ] **Step 2.3: Replace `pipes/account/templates/register.html`**

Replace the entire file with:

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
              <label for="id_first_name" class="form-label">First Name <span class="text-danger">*</span></label>
              <input type="text" class="form-control{% if form.first_name.errors %} is-invalid{% endif %}"
                     id="id_first_name" name="first_name"
                     value="{{ form.first_name.value|default_if_none:'' }}" required maxlength="150" />
              {% if form.first_name.errors %}
                <div class="invalid-feedback">{{ form.first_name.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_last_name" class="form-label">Last Name <span class="text-danger">*</span></label>
              <input type="text" class="form-control{% if form.last_name.errors %} is-invalid{% endif %}"
                     id="id_last_name" name="last_name"
                     value="{{ form.last_name.value|default_if_none:'' }}" required maxlength="150" />
              {% if form.last_name.errors %}
                <div class="invalid-feedback">{{ form.last_name.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_email" class="form-label">Email <span class="text-danger">*</span></label>
              <input type="email" class="form-control{% if form.email.errors %} is-invalid{% endif %}"
                     id="id_email" name="email"
                     value="{{ form.email.value|default_if_none:'' }}" required maxlength="150" />
              {% if form.email.errors %}
                <div class="invalid-feedback">{{ form.email.errors|join:" " }}</div>
              {% endif %}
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
            <h6 class="text-muted mt-4 mb-2">Password</h6>
            <hr class="mt-0 mb-3">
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

- [ ] **Step 2.4: Run full account test suite — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK` — all tests pass.

- [ ] **Step 2.5: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: registration form layout — personal info group, password section heading"
```
