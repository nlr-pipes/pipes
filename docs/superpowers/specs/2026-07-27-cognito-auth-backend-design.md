# Design: CognitoAuthBackend

**Date:** 2026-07-27  
**Status:** Approved

---

## Overview

Add `CognitoAuthBackend` to integrate AWS Cognito as an alternative identity provider using
the credential-proxy pattern (USER_PASSWORD_AUTH flow). The active backend is selected at
deployment time via the `PIPES_AUTH_BACKEND` environment variable. Default is `DJANGO`
(`InternalAuthBackend`). Password change and logout are extended to be Cognito-aware when
Cognito is active. MFA is out of scope for this design.

---

## 1. Environment Switching

### New env vars

| Variable | Required when | Purpose |
|----------|--------------|---------|
| `PIPES_AUTH_BACKEND` | optional | `DJANGO` (default) or `COGNITO` |
| `AWS_COGNITO_USER_POOL_ID` | `PIPES_AUTH_BACKEND=COGNITO` | Identifies the User Pool |
| `AWS_COGNITO_APP_CLIENT_ID` | `PIPES_AUTH_BACKEND=COGNITO` | App client with USER_PASSWORD_AUTH enabled |

### Settings logic (`pipes/settings/base.py`)

```python
_AUTH_BACKEND = os.environ.get("PIPES_AUTH_BACKEND", "DJANGO")

if _AUTH_BACKEND == "COGNITO":
    AUTHENTICATION_BACKENDS = [
        "pipes.accounts.backends.CognitoAuthBackend",
        "django.contrib.auth.backends.ModelBackend",
    ]
    AWS_COGNITO_USER_POOL_ID = os.environ["AWS_COGNITO_USER_POOL_ID"]
    AWS_COGNITO_APP_CLIENT_ID = os.environ["AWS_COGNITO_APP_CLIENT_ID"]
else:
    AUTHENTICATION_BACKENDS = [
        "pipes.accounts.backends.InternalAuthBackend",
        "django.contrib.auth.backends.ModelBackend",
    ]
```

`os.environ["KEY"]` (no default) raises `KeyError` at startup if a required Cognito variable
is missing — fail fast, same pattern Django uses for `SECRET_KEY`. The Cognito settings are
not defined in the `DJANGO` branch.

boto3 uses the existing AWS credential chain (same as S3/SES — no new credential wiring).
Add `boto3` explicitly to `requirements/base.txt`.

---

## 2. CognitoAuthBackend

Location: `pipes/accounts/backends.py` (alongside `InternalAuthBackend`).

### authenticate()

1. Call `boto3.client("cognito-idp").initiate_auth` with `USER_PASSWORD_AUTH` flow, passing
   `USERNAME=username` (email) and `PASSWORD=password`.
2. On success (`AuthenticationResult` present in response):
   - Store `AuthenticationResult["AccessToken"]` in `request.session["_cognito_access_token"]`.
   - Look up `User.objects.get(email__iexact=username)`.
   - If not found, auto-provision: create `User(username=email, email=email, is_active=True)`
     with `set_unusable_password()`.
   - Return the `User`.
3. On any exception (`NotAuthorizedException`, `UserNotFoundException`, `ClientError`, network
   error) → return `None`. Django tries the next backend; the login form shows its generic
   error message.

### get_user()

Standard Django pattern — `User.objects.get(pk=user_id)`, return `None` on `DoesNotExist`.
Identical to `InternalAuthBackend.get_user`.

---

## 3. Password Change

### CognitoPasswordChangeView

Location: `pipes/accounts/views/CognitoPasswordChangeView.py`.

- Extends `LoginRequiredMixin`, `FormView`.
- Form fields: `old_password`, `new_password1`, `new_password2`.
- On valid submit:
  1. Retrieve `_cognito_access_token` from session.
  2. Call `boto3.client("cognito-idp").change_password(AccessToken=..., PreviousPassword=..., ProposedPassword=...)`.
  3. On success: flash success message, redirect to `account_password_change`.
  4. On `NotAuthorizedException` (wrong old password or expired token): add form error —
     "Incorrect password, or your session has expired — please log out and log in again."
  5. On other `ClientError`: add generic form error.

### URL wiring

`account_password_change` URL in `pipes/accounts/urls.py` points to:
- `CognitoPasswordChangeView` when `os.environ.get("PIPES_AUTH_BACKEND") == "COGNITO"`
- `PasswordChangeView` otherwise

The URL name is unchanged so all existing template links work without modification.

---

## 4. Logout

### CognitoLogoutView

Location: `pipes/accounts/views/CognitoLogoutView.py`.

Extends the existing `LogoutView`. Before delegating to the parent:

1. Retrieve `_cognito_access_token` from session.
2. If present, call `boto3.client("cognito-idp").global_sign_out(AccessToken=access_token)`.
3. Swallow any exception — session clearance must always proceed.
4. Call `super().dispatch(...)` which clears the Django session (including the token).

### URL wiring

`account_logout` URL points to:
- `CognitoLogoutView` when `os.environ.get("PIPES_AUTH_BACKEND") == "COGNITO"`
- `LogoutView` otherwise

---

## 5. Files Changed

| File | Change |
|------|--------|
| `pipes/settings/base.py` | Dynamic `AUTHENTICATION_BACKENDS` + Cognito settings |
| `pipes/accounts/backends.py` | Add `CognitoAuthBackend` |
| `pipes/accounts/views/CognitoPasswordChangeView.py` | New view |
| `pipes/accounts/views/CognitoLogoutView.py` | New view |
| `pipes/accounts/views/__init__.py` | Export new views |
| `pipes/accounts/urls.py` | Conditional URL routing for password change + logout |
| `requirements/base.txt` | Add `boto3` explicitly |
| `docs/ADRs/0002-user-authentication.md` | Document Cognito backend + new env vars |

---

## 6. Out of Scope

- MFA (TOTP/SMS challenge flow) — deferred.
- Registration via Cognito — Cognito users are auto-provisioned on first login only.
- Token refresh — access token expiry is handled gracefully at password-change time
  (user told to re-login); proactive refresh is not implemented.
- Cognito hosted UI / OAuth2 redirect flow.
