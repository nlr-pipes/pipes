# ADR 0002 — Authentication

**Date:** 2026-05-08  
**Updated:** 2026-11-09, 2026-12-18, 2026-12-21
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
based on this value.

In `DJANGO` mode, `django.contrib.auth.backends.ModelBackend` is included alongside
`InternalAuthBackend` so Django admin and management commands work. In `COGNITO` mode,
`ModelBackend` is intentionally excluded — only `CognitoAuthBackend` is active, preventing
local-password users from bypassing Cognito.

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

### Registration flow

#### InternalAuthBackend — email activation

New accounts are created with `is_active=False`. An activation link containing a `uidb64` +
`token` is emailed to the registrant. Clicking the link sets `is_active=True`.

Token invalidation is handled by `AccountActivationTokenGenerator`
(`pipes/accounts/tokens.py`), which hashes `user.pk`, `user.is_active`, and
`user.date_joined`. The token becomes invalid the moment `is_active` flips to `True`.

URL pattern: `/account/activate/<uidb64>/<token>/`

#### CognitoAuthBackend — self-signup with email verification

`CognitoRegisterView` uses the same `RegistrationForm` but invokes Cognito's `sign_up` API
instead of creating a Django user directly, passing `given_name`, `family_name`, and
`custom:organization` as Cognito user attributes alongside `email` — Cognito itself is the
attribute source of record, not just the session. Cognito emails a verification code to the
registrant. The pending registration details (email, name, organization) are also stashed in the
session under `_cognito_pending_registration` as a fallback; no Django `User` is created yet.

The user is redirected to `CognitoRegisterConfirmView` where they enter the code. On valid
submission, `confirm_sign_up` is called; on success, the view calls `admin_get_user` to read
back the authoritative `given_name`/`family_name`/`custom:organization` attributes from
Cognito (falling back to the session copy only if that call fails), then the Django `User` is
created with those values, `is_active=True`, and an unusable password (same as
auto-provisioning on first login); the `Organization` is looked up/created by name and the
`UserProfile` is created linking `user` to it. The session key is cleared and the user is
redirected to login.

Accessing `/account/register/confirm/` without a pending session key redirects back to
`/account/register/`. A "Resend code" button calls `resend_confirmation_code`.

`CodeMismatchException` and `ExpiredCodeException` from Cognito map to a field error on
`code`. `UsernameExistsException` from `sign_up` maps to a field error on `email`. The
`RegistrationForm` also checks for a duplicate Django email before calling Cognito, so
re-registration of a confirmed user is caught immediately.

Self-registration must be enabled on the Cognito User Pool app client for `sign_up` to
succeed.

### Email backend: AWS SES in production, `.eml` files in development

`settings/base.py` uses `django_ses.SESBackend` with `AWS_SES_REGION_NAME` (default:
`us-west-2`) and `DEFAULT_FROM_EMAIL` from environment. `settings/local.py` overrides to
`LocalFileEmailBackend` (ADR 0042 §5), which saves each activation email as an `.eml` file in
`local-emails/` and logs one line — no SES credentials required locally.

In `COGNITO` mode, Cognito itself sends the verification code email directly via SES (not
via Django's email backend). The Cognito User Pool must be configured to use Amazon SES as
its email provider with an SES-verified sender identity. The SES identity's resource-based
policy must grant `cognito-idp.amazonaws.com` permission to call `ses:SendEmail` and
`ses:SendRawEmail`, scoped to the User Pool ARN.

### Password reset

`InternalAuthBackend` deployments use Django's built-in generic password-reset views
(`PasswordResetView` → `PasswordResetDoneView` → `PasswordResetConfirmView` →
`PasswordResetCompleteView`), each subclassed only to set `template_name` and sidebar-hidden
context — the same thin-wrapper pattern as `LoginView`/`PasswordChangeView`. Django's built-in
`PasswordResetForm` already guards against account enumeration: it silently no-ops for
unknown, inactive, or unusable-password emails while still redirecting to the same "check your
email" page, so no custom form is needed. The emailed link contains a `uidb64` + token pair
(via `django.contrib.auth.tokens.default_token_generator`, not the activation token generator)
and follows Django's internal `reset_url_token` redirect (the token is swapped for a
session-backed placeholder on first GET, so it never sits in browser history).

`CognitoAuthBackend` deployments mirror the registration request/confirm split:
`CognitoForgotPasswordView` calls Cognito's `forgot_password` API and stashes the email in
`request.session["_cognito_password_reset_email"]`; `CognitoResetPasswordConfirmView` collects
a verification code + new password and calls `confirm_forgot_password`. `UserNotFoundException`
from `forgot_password` is swallowed (treated as success) so the response doesn't reveal whether
an email is registered — Cognito's own "prevent user existence errors" app-client setting is not
assumed. `CodeMismatchException`/`ExpiredCodeException` map to a `code` field error;
`InvalidPasswordException` maps to a `new_password1` field error. A "Resend code" action re-calls
`forgot_password`. `forgot_password` and `confirm_forgot_password` are unauthenticated public
Cognito operations requiring no additional IAM permissions.

The `account_password_reset` URL name is shared between both backends via the same router-function
pattern as `account_password_change` (both request forms just take an email); the confirm steps use
separate URL names (`account_password_reset_confirm` for Django's tokenized link,
`account_password_reset_verify` for Cognito's code-entry form) since their shapes differ — the
same reason `account_activate` and `account_register_confirm` are separate URLs. A "Forgot
password?" link on the login page points at `account_password_reset` for both backends.

### Views and URLs

| URL | View | Name |
|-----|------|------|
| `/account/register/` | `RegisterView` / `CognitoRegisterView` | `account_register` |
| `/account/register/confirm/` | `RegisterConfirmView` / `CognitoRegisterConfirmView` | `account_register_confirm` |
| `/account/activate/<uidb64>/<token>/` | `ActivateView` | `account_activate` |
| `/account/login/` | `LoginView` | `account_login` |
| `/account/logout/` | `LogoutView` / `CognitoLogoutView` | `account_logout` |
| `/account/password-change/` | `PasswordChangeView` / `CognitoPasswordChangeView` | `account_password_change` |
| `/account/password-reset/` | `PasswordResetView` / `CognitoForgotPasswordView` | `account_password_reset` |
| `/account/password-reset/done/` | `PasswordResetDoneView` | `account_password_reset_done` |
| `/account/password-reset/confirm/<uidb64>/<token>/` | `PasswordResetConfirmView` | `account_password_reset_confirm` |
| `/account/password-reset/complete/` | `PasswordResetCompleteView` | `account_password_reset_complete` |
| `/account/password-reset/verify/` | `CognitoResetPasswordConfirmView` | `account_password_reset_verify` |

### Cognito User Pool requirements

The following must be configured on the AWS Cognito User Pool before enabling
`PIPES_AUTH_BACKEND=COGNITO`:

**User Pool settings:**
- Sign-in option: **Email** (users log in with their email address, not a username)
- User account confirmation: accounts must be confirmed before login is possible (Cognito
  rejects unconfirmed users at `initiate_auth` time)
- A custom attribute `custom:organization` (String) must be defined on the User Pool —
  `sign_up` writes it and `admin_get_user` reads it back as the organization's source of
  record

**App client settings (under the App client used by PIPES):**
- Authentication flows: **ALLOW_USER_PASSWORD_AUTH** must be enabled
- **ALLOW_REFRESH_TOKEN_AUTH** should be enabled (needed for future token refresh support)
- Client secret: must be **disabled** — boto3's `initiate_auth` with `USER_PASSWORD_AUTH`
  does not support secret hashing without additional HMAC signing; a public client (no
  secret) is the correct configuration for this flow
- Self-registration: must be **enabled** (`sign_up` is called during registration; if
  disabled, only admin-created users can exist in the pool)
- Writable attributes for the app client must include `given_name`, `family_name`, and
  `custom:organization` (`sign_up` sets all three)

**IAM / boto3 credentials:**
- The AWS credentials available to the PIPES process must have permission to call
  `cognito-idp:InitiateAuth`, `cognito-idp:ChangePassword`, `cognito-idp:GlobalSignOut`, and
  `cognito-idp:AdminGetUser` on the User Pool. `sign_up`, `confirm_sign_up`, and
  `resend_confirmation_code` are unauthenticated public Cognito operations that require no
  IAM permissions.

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
- Cognito users are provisioned in the local Django DB after email confirmation (via `CognitoRegisterConfirmView`) or auto-provisioned on first login if they pre-exist in the pool.
- The login template uses `type="email"` input with `name="username"` (Django form contract).
- Cognito access tokens (~1 hour lifetime) are stored in the Django session; users must
  re-login to change their password after token expiry.
