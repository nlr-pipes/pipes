## Context

PIPES currently has no self-service registration. New users are created by admins. The `pipes/account` app wraps Django's built-in `User` model with a thin `Account` profile and handles login/logout/token/password-change views. Login currently accepts `username` + `password` via Django's stock `AuthenticationForm`.

No email infrastructure exists yet — `requirements.txt` has no `django-ses`, and `settings/base.py` has no `EMAIL_BACKEND`. The login template hard-codes a "Username" label.

## Goals / Non-Goals

**Goals:**
- Self-service registration via email + password
- New accounts default to `is_active=False`; activated by clicking a link in a verification email
- Email sent via **django-ses** (latest, using `SESv2EmailBackend`)
- Login credential changed to email (no model changes — `email` field on Django's `User` is used as the credential; `username` is auto-populated from the email)
- No custom `User` model — use Django's built-in `auth.User` throughout

**Non-Goals:**
- Social/OAuth login
- Admin-triggered account approval workflows
- Email change / re-verification after registration
- Password reset flow (separate concern)

## Decisions

### 1. Email as login credential without a custom User model

Django's `authenticate()` defaults to matching on `username`. To accept email as the credential without subclassing `AbstractUser`, we add a custom authentication backend (`EmailBackend`) that looks up `User` by `email` and delegates password validation to `user.check_password()`.

The registration form sets `username = email` so the field is populated and unique constraints are satisfied. This is the standard approach when a custom `User` model is not desired.

**Alternatives considered:**
- Custom `AbstractUser` — too invasive; breaks existing FK references and requires a squashed migration
- Override `AuthenticationForm.clean()` — works but is fragile; a backend is the documented Django extension point

### 2. Activation token strategy

Use Django's built-in `PasswordResetTokenGenerator` (re-purposed as an activation token generator) to produce `uid`/`token` pairs encoded in the activation URL. This reuses battle-tested, time-limited token logic already in Django without adding dependencies.

Token URL pattern: `/account/activate/<uidb64>/<token>/`

`uidb64` is `urlsafe_base64_encode(force_bytes(user.pk))`. Token validity window defaults to `PASSWORD_RESET_TIMEOUT` (3 days).

**Alternatives considered:**
- Store a UUID token in the DB — adds a migration and a model; unnecessary given Django's built-in generator
- `itsdangerous` / JWT — extra dependencies; no benefit over Django's generator

### 3. Django SES backend

Use `django-ses` with `SESv2EmailBackend` (the v2 API, available in django-ses ≥ 3.x). Configure:

```python
EMAIL_BACKEND = "django_ses.SESv2EmailBackend"
AWS_SES_REGION_NAME = env("AWS_SES_REGION_NAME", default="us-east-1")
AWS_SES_REGION_ENDPOINT = f"email.{AWS_SES_REGION_NAME}.amazonaws.com"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL")
```

IAM credentials are resolved via the standard boto3 credential chain (instance profile in prod, `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` env vars in dev).

**Alternatives considered:**
- `django.core.mail.backends.smtp.EmailBackend` — simpler for dev but not the target production stack
- `django.core.mail.backends.console.EmailBackend` — dev-only; not suitable for production

### 4. Registration form

A plain `forms.Form` (not `ModelForm`) to control field exposure explicitly:
- `email` (EmailField, unique-validated)
- `password1` / `password2` (with Django's built-in `validate_password`)

On `save()`, creates `User(username=email, email=email, is_active=False)` and calls `user.set_password()`.

## Risks / Trade-offs

- **`username = email` truncation** → Django's `username` max length is 150 chars; email addresses up to 254 chars. Risk is low in practice, but a `MaxLengthValidator` on the email field (max=150) guards against it. **Mitigation:** enforce `max_length=150` on the email input and add a clear error message.
- **SES sandbox in dev/staging** → SES accounts start in sandbox mode; emails only reach verified addresses. **Mitigation:** document the `console` backend override for local dev in `settings/local.py`.
- **Token replay after activation** → `PasswordResetTokenGenerator` marks the token invalid once `last_login` changes (which happens on first login after activation). This is correct behavior but means the activation link is single-use. **Mitigation:** none needed; this is the desired security property.
- **Username uniqueness** → If a user tries to re-register with the same email, `User.objects.create()` will hit a DB unique constraint. **Mitigation:** validate uniqueness of `email` in the registration form before saving.

## Migration Plan

1. Add `django-ses` to `requirements.txt`
2. Add `EmailBackend`, `AccountActivationTokenGenerator` to `pipes/account/`
3. Add `RegistrationForm` to `pipes/account/`
4. Add `RegisterView` and `ActivateView` to `pipes/account/views/`
5. Wire new URLs in `pipes/account/urls.py`
6. Add registration and activation email templates
7. Update `login.html` label from "Username" to "Email"
8. Add `EMAIL_BACKEND`, `AWS_SES_*`, `DEFAULT_FROM_EMAIL` to `settings/base.py` (values from env); override with `console` backend in `settings/local.py`
9. Add `pipes.account.backends.EmailBackend` to `AUTHENTICATION_BACKENDS` in `settings/base.py`

**Rollback:** all changes are additive. Removing the new URLs and views restores the previous state. No migrations are required.

## Open Questions

- None — requirements are fully specified. SES credentials and `DEFAULT_FROM_EMAIL` values will be environment-specific and are outside the scope of this change.
