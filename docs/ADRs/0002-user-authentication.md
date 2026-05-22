# ADR 0002 — Authentication

**Date:** 2026-05-08  
**Status:** Implemented

---

## Context

PIPES needed a self-service registration flow so new users could sign up without admin
intervention. Django's default login uses a `username` field, but users should identify
themselves by email. Transactional email for account activation needed to go through AWS SES
in production while staying simple in local development.

---

## Decision

### Login credential: email instead of username

A custom `EmailBackend` (`pipes/account/backends.py`) authenticates by looking up
`User.objects.get(email=username)`. Django's `AuthenticationForm` still submits the field
as `username` — the backend receives it as the `username` kwarg and resolves it to an email.

The standard `ModelBackend` is kept as a fallback so Django admin and management commands
continue to work.

```python
AUTHENTICATION_BACKENDS = [
    "pipes.accounts.backends.EmailBackend",
    "django.contrib.auth.backends.ModelBackend",
]
```

### Registration flow: email activation

New accounts are created with `is_active=False`. An activation link containing a
`uidb64` + `token` is emailed to the registrant. Clicking the link sets `is_active=True`.

Token invalidation is handled by `AccountActivationTokenGenerator`
(`pipes/account/tokens.py`), which hashes `user.pk`, `user.is_active`, and
`user.date_joined`. The token becomes invalid the moment `is_active` flips to `True`.

URL pattern: `/account/activate/<uidb64>/<token>/`

### Email backend: AWS SES v2 in production, console in development

```python
# base.py
EMAIL_BACKEND = "django_ses.SESv2EmailBackend"
AWS_SES_REGION_NAME = os.environ.get("AWS_SES_REGION_NAME", "us-east-1")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL")
```

`settings/local.py` overrides `EMAIL_BACKEND` to `django.core.mail.backends.console.EmailBackend`
so activation emails print to stdout during development — no SES credentials required locally.

### Views and URLs

| URL | View | Name |
|-----|------|------|
| `/account/register/` | `RegisterView` | `account_register` |
| `/account/register/confirm/` | `RegisterConfirmView` | `account_register_confirm` |
| `/account/activate/<uidb64>/<token>/` | `ActivateView` | `account_activate` |
| `/account/login/` | `LoginView` | `account_login` |
| `/account/logout/` | `LogoutView` | `account_logout` |

### Django app

All auth code lives in `pipes/accounts`. No separate app for registration.

---

## Alternatives Considered

- **django-allauth** — rejected; adds significant complexity and dependencies for a flow
  we can implement with ~150 lines of code using Django builtins.
- **Username-based login** — rejected; users don't remember usernames, email is the
  natural identifier.
- **Cognito-only auth** — kept as a future option via `PIPES_AUTH_BACKEND=COGNITO` env var;
  the `EmailBackend` path is for `PIPES_AUTH_BACKEND=DJANGO`.

---

## Consequences

- `django-ses>=3.0` is a production dependency (`requirements.txt`).
- `AWS_SES_REGION_NAME` and `DEFAULT_FROM_EMAIL` env vars must be set in production.
- Inactive users cannot log in — `EmailBackend.authenticate` checks `user.is_active`.
- The login template uses `type="email"` input with `name="username"` (Django form contract).
