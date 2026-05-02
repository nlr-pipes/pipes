## Why

PIPES currently has no self-service user registration flow — new users must be manually created by an administrator. Adding email-based registration with activation gives users a frictionless onboarding path while keeping accounts inactive until email ownership is verified.

## What Changes

- New registration page (`/account/register/`) where visitors enter their email and password
- New email activation flow: upon registration, an activation link is emailed to the user; clicking it activates the account
- Login field changed from username to email (Django's default `User` model is retained; `email` is used as the authentication credential)
- New users are created with `is_active=False` until they click the activation link
- Transactional emails (activation link) sent via **Django SES** (latest `django-ses` package)

## Capabilities

### New Capabilities

- `user-registration`: Email-based self-service account creation with inactive-by-default state and email/password credentials
- `email-activation`: Token-based account activation via emailed link; clicking the link sets `is_active=True`
- `ses-email`: Django SES email backend configuration for sending transactional email

### Modified Capabilities

- `account-login`: Login credential changed from username to email (email passed as `username` field to Django's `authenticate()`, or via a custom authentication backend)

## Impact

- **`pipes/account/`** — new views (`RegisterView`, `ActivateView`), forms (`RegistrationForm`), URLs, and templates
- **`pipes/account/backends.py`** — email-based authentication backend (or form-level override)
- **`pipes/settings/base.py`** — `EMAIL_BACKEND`, `AWS_SES_*` settings, `DEFAULT_FROM_EMAIL`
- **`requirements.txt`** — add `django-ses` (latest)
- **No database schema changes** — uses Django's built-in `User` model fields (`email`, `is_active`) and `PasswordResetTokenGenerator` for activation tokens
- **No breaking API changes** — registration and activation are web-only flows
