# Registration Improvement — Design Spec

**Date:** 2026-05-08  
**Status:** Approved

---

## Overview

Extend the user registration form to collect first name, last name, and organization in
addition to the existing email and password fields. On save, populate Django's built-in
`User.first_name` / `User.last_name` fields and create a `UserProfile` linked to an
`Organization` record (create-or-match by name, case-insensitive).

---

## Data & Models

No schema migrations required. All necessary models already exist:

- `User.first_name`, `User.last_name` — built-in Django fields, currently unused at registration
- `UserProfile` (`pipes/account/models.py`) — `OneToOne → User`, `FK → Organization`; currently never created during registration
- `Organization` (`pipes/account/models.py`) — `name`, `normalized_name` (nullable), `domain` (nullable)

`RegistrationForm.save()` will execute three steps inside a single `transaction.atomic()` block:

1. `User.objects.create_user(email, first_name, last_name, is_active=False)`
2. `org, _ = Organization.objects.get_or_create(name__iexact=org_name, defaults={"name": org_name})` — case-insensitive match; creates if absent. `normalized_name` and `domain` left null on auto-create.
3. `UserProfile.objects.create(user=user, organization=org)`

Using `transaction.atomic()` ensures a failure at step 2 or 3 does not leave an orphaned `User`.

---

## Form & Validation

`RegistrationForm` gains four new fields:

| Field | Type | Validation |
|-------|------|------------|
| `first_name` | `CharField(max_length=150)` | Required |
| `last_name` | `CharField(max_length=150)` | Required |
| `organization` | `CharField(max_length=256)` | Required, stripped of whitespace |

Field order: First Name, Last Name, Email, Organization, Password, Confirm Password.

The existing `clean_email`, `clean_password1`, and `clean_password2` methods are unchanged.

---

## Template

`register.html` is updated with:

- First Name and Last Name rendered side-by-side in a two-column Bootstrap row (`col-6` each)
- Organization as a full-width text input with placeholder `"e.g. NREL"`
- All new fields follow the existing error-display pattern (`is-invalid` + `invalid-feedback`)

Field order in the rendered form: First Name / Last Name (row), Email, Organization, Password, Confirm Password.

`RegisterView` requires no changes — it passes the form to the template unchanged.

---

## Files Changed

| Action | File |
|--------|------|
| Modify | `pipes/account/forms.py` |
| Modify | `pipes/account/templates/register.html` |
| Modify | `pipes/account/tests.py` |

---

## Testing

Existing tests cover the email uniqueness and password validation paths. New tests to add:

- `test_valid_form_saves_user_with_name_and_profile` — full valid submission creates `User` with correct `first_name`/`last_name`, creates `UserProfile`, creates `Organization`
- `test_valid_form_matches_existing_organization` — submitting an org name that matches an existing one (case-insensitive) reuses the existing `Organization` record
- `test_first_name_required` — blank `first_name` fails validation
- `test_last_name_required` — blank `last_name` fails validation
- `test_organization_required` — blank `organization` fails validation
- `test_register_page_has_first_name_last_name_organization_inputs` — template smoke test
