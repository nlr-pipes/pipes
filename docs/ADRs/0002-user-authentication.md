# ADR 0002 — Authentication

**Date:** 2026-05-08  
**Updated:** 2026-07-27  
**Status:** Implemented

---

## Context

PIPES needed a self-service registration flow so new users could sign up without admin
intervention. Django's default login uses a `username` field, but users should identify
themselves by email. Transactional email for account activation needed to go through AWS SES
in production while staying simple in local development.

PIPES also needs to support AWS Cognito as an alternative identity provider for organizations
that manage identity externally. Both backends use email as the login identifier.

---

## Decision

### Authentication backend selection

The active backend is selected at deployment time via the `PIPES_AUTH_BACKEND` environment
variable (default: `DJANGO`). `settings/base.py` builds `AUTHENTICATION_BACKENDS` dynamically
based on this value. `django.contrib.auth.backends.ModelBackend` is always included as a
fallback so Django admin and management commands continue to work regardless of the active mode.

Two backends are available:

| Class | Active when | Credential store |
|-------|-------------|-----------------|
| `InternalAuthBackend` | `PIPES_AUTH_BACKEND=DJANGO` (default) | Django `User` model |
| `CognitoAuthBackend` | `PIPES_AUTH_BACKEND=COGNITO` | AWS Cognito User Pool |

### InternalAuthBackend

`InternalAuthBackend` (`pipes/accounts/backends.py`) authenticates by looking up
`User.objects.get(email__iexact=username)`. Django's `AuthenticationForm` still submits the
field as `username` — the backend receives it as the `username` kwarg and resolves it to an
email. Returns `None` on `DoesNotExist` or `MultipleObjectsReturned`. Checks `user.is_active`
before returning.

### CognitoAuthBackend

`CognitoAuthBackend` (`pipes/accounts/backends.py`) uses the `USER_PASSWORD_AUTH` flow via
boto3. On successful authentication, Cognito returns an access token which is stored in
`request.session["_cognito_access_token"]` for use by password change and logout. If no local
`User` row exists for the authenticating email, one is auto-provisioned with an unusable
password and `is_active=True`. Any Cognito exception returns `None`.

Two additional environment variables are required when `PIPES_AUTH_BACKEND=COGNITO`:

| Variable | Purpose |
|----------|---------|
| `AWS_COGNITO_USER_POOL_ID` | Identifies the User Pool |
| `AWS_COGNITO_APP_CLIENT_ID` | App client with USER_PASSWORD_AUTH enabled |
| `AWS_COGNITO_REGION_NAME` | AWS region of the User Pool (e.g. `us-west-2`) |

Both are required at startup — missing values raise `KeyError` immediately rather than at
first login.

### Password change

`InternalAuthBackend` deployments use the existing `PasswordChangeView`, which updates the
local Django `User` password.

`CognitoAuthBackend` deployments use `CognitoPasswordChangeView`, which calls Cognito's
`change_password` API using the access token stored in session. If the token has expired
(~1 hour lifetime), the user is shown an error directing them to log out and back in. The
`account_password_change` URL name is unchanged so all template links work in both modes.

### Logout

`InternalAuthBackend` deployments use the existing `LogoutView`, which clears the Django
session.

`CognitoAuthBackend` deployments use `CognitoLogoutView`, which first calls Cognito's
`global_sign_out` API to invalidate the access token server-side, then delegates to the
parent `LogoutView` to clear the Django session. Any Cognito error is swallowed — session
clearance always proceeds. The `account_logout` URL name is unchanged.

### Registration flow: email activation

Applies to `InternalAuthBackend` deployments only. New accounts are created with
`is_active=False`. An activation link containing a `uidb64` + `token` is emailed to the
registrant. Clicking the link sets `is_active=True`.

Token invalidation is handled by `AccountActivationTokenGenerator`
(`pipes/accounts/tokens.py`), which hashes `user.pk`, `user.is_active`, and
`user.date_joined`. The token becomes invalid the moment `is_active` flips to `True`.

URL pattern: `/account/activate/<uidb64>/<token>/`

### Email backend: AWS SES in production, console in development

`settings/base.py` uses `django_ses.SESBackend` with `AWS_SES_REGION_NAME` (default:
`us-west-2`) and `DEFAULT_FROM_EMAIL` from environment. `settings/local.py` overrides to
`console.EmailBackend` so activation emails print to stdout — no SES credentials required
locally.

### Views and URLs

| URL | View | Name |
|-----|------|------|
| `/account/register/` | `RegisterView` | `account_register` |
| `/account/register/confirm/` | `RegisterConfirmView` | `account_register_confirm` |
| `/account/activate/<uidb64>/<token>/` | `ActivateView` | `account_activate` |
| `/account/login/` | `LoginView` | `account_login` |
| `/account/logout/` | `LogoutView` / `CognitoLogoutView` | `account_logout` |
| `/account/password-change/` | `PasswordChangeView` / `CognitoPasswordChangeView` | `account_password_change` |

### Cognito User Pool requirements

The following must be configured on the AWS Cognito User Pool before enabling
`PIPES_AUTH_BACKEND=COGNITO`:

**User Pool settings:**
- Sign-in option: **Email** (users log in with their email address, not a username)
- User account confirmation: accounts must be confirmed before login is possible (Cognito
  rejects unconfirmed users at `initiate_auth` time)

**App client settings (under the App client used by PIPES):**
- Authentication flows: **ALLOW_USER_PASSWORD_AUTH** must be enabled
- **ALLOW_REFRESH_TOKEN_AUTH** should be enabled (needed for future token refresh support)
- Client secret: must be **disabled** — boto3's `initiate_auth` with `USER_PASSWORD_AUTH`
  does not support secret hashing without additional HMAC signing; a public client (no
  secret) is the correct configuration for this flow

**IAM / boto3 credentials:**
- The AWS credentials available to the PIPES process must have permission to call
  `cognito-idp:InitiateAuth`, `cognito-idp:ChangePassword`, and
  `cognito-idp:GlobalSignOut` on the User Pool

### Django app

All auth code lives in `pipes/accounts`. No separate app for registration.

---

## Alternatives Considered

- **django-allauth** — rejected; adds significant complexity and dependencies for a flow
  we can implement with ~150 lines of code using Django builtins. Allauth's Cognito provider
  uses the OAuth2 hosted UI redirect flow, not credential proxy.
- **Username-based login** — rejected; users don't remember usernames, email is the
  natural identifier.
- **pycognito library** — rejected; adds a dependency for SRP support that provides no
  benefit since `USER_PASSWORD_AUTH` is already enabled on the User Pool.
- **Cognito hosted UI (OAuth2 redirect)** — rejected; the credential-proxy pattern keeps
  the PIPES login form and avoids redirecting users to an external domain.
- **MFA support** — deferred; requires a two-step login flow (credentials → OTP challenge)
  that is out of scope for the initial Cognito integration.

---

## Consequences

- `django-ses>=4.7.2` and `boto3` are production dependencies.
- `AWS_SES_REGION_NAME` and `DEFAULT_FROM_EMAIL` env vars must be set in production.
- `AWS_COGNITO_USER_POOL_ID`, `AWS_COGNITO_APP_CLIENT_ID`, and `AWS_COGNITO_REGION_NAME` must
  be set when `PIPES_AUTH_BACKEND=COGNITO`.
- Inactive users cannot log in via `InternalAuthBackend` — `authenticate` checks `user.is_active`.
- Cognito users are auto-provisioned in the local Django DB on first login.
- The login template uses `type="email"` input with `name="username"` (Django form contract).
- Cognito access tokens (~1 hour lifetime) are stored in the Django session; users must
  re-login to change their password after token expiry.
