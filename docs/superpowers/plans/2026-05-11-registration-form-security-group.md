# Registration Form — Account Security Group Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the "Password" heading + `<hr>` separator with a `bg-light` card panel labelled "Account Security" to make the password group visually distinct and eliminate the redundant double-use of the word "Password".

**Architecture:** Single template change only — wrap the two password fields in a Bootstrap card div and update the heading text. One existing test updated to assert `"Account Security"` instead of `"Password"`. No changes to `forms.py`, models, or views.

**Tech Stack:** Django 5.x, Bootstrap 5 template, `pipes/accounts` app.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/account/templates/register.html` | Replace `<h6>Password</h6><hr>` with `bg-light` card panel |
| Modify | `pipes/account/tests.py` | Update heading test to assert `"Account Security"` |

---

### Task 1: Update the password section heading and panel

**Files:**
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/account/tests.py`

- [ ] **Step 1.1: Update the existing heading test to assert "Account Security"**

In `pipes/account/tests.py`, replace the body of `test_register_page_has_password_section_heading`:

```python
def test_register_page_has_password_section_heading(self):
    response = self.client.get(reverse("account_register"))
    content = response.content.decode()
    security_heading_pos = content.index("Account Security")
    password_input_pos = content.index('id="id_password1"')
    self.assertLess(security_heading_pos, password_input_pos)
```

- [ ] **Step 1.2: Run the test — expect FAIL**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts.tests.RegisterTemplateTest.test_register_page_has_password_section_heading --settings pipes.settings.local -v 2"
```

Expected: `ValueError: substring not found` — `"Account Security"` does not exist in the template yet.

- [ ] **Step 1.3: Replace `pipes/account/templates/register.html`**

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
            <div class="card bg-light rounded p-3 mt-4">
              <h6 class="text-muted mb-3">Account Security</h6>
              <div class="mb-3">
                <label for="id_password1" class="form-label">Password <span class="text-danger">*</span></label>
                <input type="password" class="form-control{% if form.password1.errors %} is-invalid{% endif %}"
                       id="id_password1" name="password1" required />
                {% if form.password1.errors %}
                  <div class="invalid-feedback">{{ form.password1.errors|join:" " }}</div>
                {% endif %}
              </div>
              <div class="mb-0">
                <label for="id_password2" class="form-label">Confirm Password <span class="text-danger">*</span></label>
                <input type="password" class="form-control{% if form.password2.errors %} is-invalid{% endif %}"
                       id="id_password2" name="password2" required />
                {% if form.password2.errors %}
                  <div class="invalid-feedback">{{ form.password2.errors|join:" " }}</div>
                {% endif %}
              </div>
            </div>
            <button type="submit" class="btn w-100 mt-4" style="background-color: #7DA544; color: white;">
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

- [ ] **Step 1.4: Run full account test suite — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK` — all 38 tests pass.

- [ ] **Step 1.5: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: replace password heading with Account Security card panel"
```
