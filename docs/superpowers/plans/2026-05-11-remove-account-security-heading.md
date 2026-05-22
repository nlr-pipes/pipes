# Remove Account Security Heading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the "Account Security" `<h6>` heading from the password card panel, keeping the `bg-light` card panel itself intact.

**Architecture:** Single line removed from `register.html`. The existing heading test is deleted since there is no longer a heading to assert. All other tests are unchanged.

**Tech Stack:** Django 5.x, Bootstrap 5 template, `pipes/accounts` app.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/account/templates/register.html` | Remove `<h6 class="text-muted mb-3">Account Security</h6>` |
| Modify | `pipes/account/tests.py` | Delete `test_register_page_has_password_section_heading` |

---

### Task 1: Remove the heading and its test

**Files:**
- Modify: `pipes/account/templates/register.html`
- Modify: `pipes/account/tests.py`

- [ ] **Step 1.1: Delete `test_register_page_has_password_section_heading` from `pipes/account/tests.py`**

Remove these lines from `RegisterTemplateTest`:

```python
    def test_register_page_has_password_section_heading(self):
        response = self.client.get(reverse("account_register"))
        content = response.content.decode()
        security_heading_pos = content.index("Account Security")
        password_input_pos = content.index('id="id_password1"')
        self.assertLess(security_heading_pos, password_input_pos)
```

- [ ] **Step 1.2: Run tests — expect PASS (test is gone, not failing)**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK` — 37 tests (one fewer than before).

- [ ] **Step 1.3: Remove the `<h6>` heading from `pipes/account/templates/register.html`**

Remove this line from inside the `<div class="card bg-light rounded p-3 mt-4">`:

```html
              <h6 class="text-muted mb-3">Account Security</h6>
```

Also tighten the top padding slightly since there is no longer a heading — change `p-3` to `p-3` (unchanged) but adjust the first field's top margin: change the inner `<div class="mb-3">` (password1 wrapper) to `<div class="mb-3">` (unchanged — no adjustment needed, the card padding provides enough breathing room).

The resulting card block should look like:

```html
            <div class="card bg-light rounded p-3 mt-4">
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
```

- [ ] **Step 1.4: Run full account test suite — expect PASS**

```bash
docker compose exec -T app bash -c "echo yes | python manage.py test pipes.accounts --settings pipes.settings.local -v 2"
```

Expected: `OK` — 37 tests pass.

- [ ] **Step 1.5: Commit**

```bash
git add pipes/account/templates/register.html pipes/account/tests.py
git commit -m "feat: remove Account Security heading from password card panel"
```
