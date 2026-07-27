# CognitoAuthBackend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `CognitoAuthBackend` so PIPES deployments can authenticate users against an existing AWS Cognito User Pool using the credential-proxy (USER_PASSWORD_AUTH) pattern, with Cognito-aware password change and logout.

**Architecture:** A new `CognitoAuthBackend` class in `pipes/accounts/backends.py` calls boto3's `initiate_auth` and auto-provisions a local Django `User` on first login. Two new views (`CognitoPasswordChangeView`, `CognitoLogoutView`) handle password change and logout for Cognito deployments. The active backend is selected via the `PIPES_AUTH_BACKEND` env var; settings and URLs switch conditionally on its value.

**Tech Stack:** Django 4.x, boto3 (Cognito IDP client), `unittest.mock` for tests (no real Cognito needed).

## Global Constraints

- `PIPES_AUTH_BACKEND=DJANGO` (default) must leave all existing behaviour unchanged.
- No new third-party auth library — only boto3.
- Tests run via: `docker compose exec app python manage.py test pipes.accounts --settings pipes.settings.local`
- boto3 calls must never be made in tests — use `unittest.mock.patch`.
- MFA, token refresh, and registration via Cognito are out of scope.
- `AWS_COGNITO_USER_POOL_ID` and `AWS_COGNITO_APP_CLIENT_ID` are required at startup when `PIPES_AUTH_BACKEND=COGNITO`; missing values must raise `KeyError`.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `requirements/base.txt` | Modify | Add `boto3` explicitly |
| `pipes/settings/base.py` | Modify | Dynamic `AUTHENTICATION_BACKENDS` + Cognito settings |
| `pipes/accounts/backends.py` | Modify | Add `CognitoAuthBackend` alongside `InternalAuthBackend` |
| `pipes/accounts/forms.py` | Modify | Add `CognitoPasswordChangeForm` |
| `pipes/accounts/views/CognitoPasswordChangeView.py` | Create | Password change via Cognito `change_password` API |
| `pipes/accounts/views/CognitoLogoutView.py` | Create | Logout with Cognito `global_sign_out` before session clear |
| `pipes/accounts/views/__init__.py` | Modify | Export two new views |
| `pipes/accounts/urls.py` | Modify | Conditional routing for password-change and logout URLs |
| `pipes/accounts/tests.py` | Modify | Tests for `CognitoAuthBackend`, `CognitoPasswordChangeView`, `CognitoLogoutView` |

---

## Task 1: Add boto3 to requirements

**Files:**
- Modify: `requirements/base.txt`

**Interfaces:**
- Produces: `boto3` importable in the app container

- [ ] **Step 1: Add boto3 to requirements**

Open `requirements/base.txt` and add one line after `django-ses>=4.7.2`:

```
boto3>=1.34.0
```

- [ ] **Step 2: Rebuild the container to install the dependency**

```bash
docker compose build app
```

Expected: build completes without error.

- [ ] **Step 3: Verify boto3 is importable**

```bash
docker compose exec app python -c "import boto3; print(boto3.__version__)"
```

Expected: prints a version string like `1.34.x`.

- [ ] **Step 4: Commit**

```bash
git add requirements/base.txt
git commit -m "chore: add boto3 explicitly to base requirements for Cognito auth"
```

---

## Task 2: Settings — dynamic backend selection

**Files:**
- Modify: `pipes/settings/base.py` (lines ~275–279, the `AUTHENTICATION_BACKENDS` block)

**Interfaces:**
- Produces: `settings.AUTHENTICATION_BACKENDS` contains `CognitoAuthBackend` when `PIPES_AUTH_BACKEND=COGNITO`; `settings.AWS_COGNITO_USER_POOL_ID` and `settings.AWS_COGNITO_APP_CLIENT_ID` defined only in COGNITO branch

- [ ] **Step 1: Write the failing test**

In `pipes/accounts/tests.py`, add a new test class after `AuthBackendsSettingsTest`:

```python
class CognitoSettingsEnvVarTest(TestCase):
    @patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO",
                              "AWS_COGNITO_USER_POOL_ID": "us-east-1_TESTPOOL",
                              "AWS_COGNITO_APP_CLIENT_ID": "testclientid123"})
    def test_cognito_settings_loaded_from_env(self):
        # Re-import settings with patched env to verify the values are read
        from importlib import reload
        from pipes.settings import base as base_settings
        reload(base_settings)
        self.assertEqual(base_settings.AWS_COGNITO_USER_POOL_ID, "us-east-1_TESTPOOL")
        self.assertEqual(base_settings.AWS_COGNITO_APP_CLIENT_ID, "testclientid123")
```

Also add `import os` and `from unittest.mock import patch` at the top of `tests.py` if not already present.

- [ ] **Step 2: Run the test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoSettingsEnvVarTest --settings pipes.settings.local
```

Expected: `AttributeError: module has no attribute 'AWS_COGNITO_USER_POOL_ID'`

- [ ] **Step 3: Update settings/base.py**

Replace the existing `AUTHENTICATION_BACKENDS` block in `pipes/settings/base.py`:

```python
# Authentication backends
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

- [ ] **Step 4: Run the test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoSettingsEnvVarTest --settings pipes.settings.local
```

Expected: PASS.

- [ ] **Step 5: Verify existing backend test still passes**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.AuthBackendsSettingsTest --settings pipes.settings.local
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add pipes/settings/base.py pipes/accounts/tests.py
git commit -m "feat: dynamic AUTHENTICATION_BACKENDS selection via PIPES_AUTH_BACKEND env var"
```

---

## Task 3: CognitoAuthBackend

**Files:**
- Modify: `pipes/accounts/backends.py`
- Test: `pipes/accounts/tests.py`

**Interfaces:**
- Consumes: `settings.AWS_COGNITO_APP_CLIENT_ID` (read inside `authenticate`)
- Produces: `CognitoAuthBackend` class with `authenticate(request, username, password)` → `User | None` and `get_user(user_id)` → `User | None`

- [ ] **Step 1: Write the failing tests**

Add the following test class to `pipes/accounts/tests.py`:

```python
from unittest.mock import MagicMock, patch
from botocore.exceptions import ClientError


class CognitoAuthBackendTest(TestCase):
    def setUp(self):
        self.backend = CognitoAuthBackend()
        self.request = MagicMock()
        self.request.session = {}

    @patch("pipes.accounts.backends.boto3.client")
    def test_successful_login_returns_user(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {
                "AccessToken": "test-access-token",
                "IdToken": "test-id-token",
                "RefreshToken": "test-refresh-token",
            }
        }
        user = User.objects.create_user(
            username="cognito@example.com",
            email="cognito@example.com",
            is_active=True,
        )
        user.set_unusable_password()
        user.save()
        result = self.backend.authenticate(
            self.request, username="cognito@example.com", password="Password1!"
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.pk, user.pk)

    @patch("pipes.accounts.backends.boto3.client")
    def test_successful_login_stores_access_token_in_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {"AccessToken": "test-access-token"}
        }
        User.objects.create_user(
            username="cognito@example.com", email="cognito@example.com", is_active=True
        )
        self.backend.authenticate(
            self.request, username="cognito@example.com", password="Password1!"
        )
        self.assertEqual(self.request.session["_cognito_access_token"], "test-access-token")

    @patch("pipes.accounts.backends.boto3.client")
    def test_unknown_user_is_auto_provisioned(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {"AccessToken": "test-access-token"}
        }
        self.assertFalse(User.objects.filter(email="new@example.com").exists())
        result = self.backend.authenticate(
            self.request, username="new@example.com", password="Password1!"
        )
        self.assertIsNotNone(result)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.is_active)
        self.assertFalse(user.has_usable_password())

    @patch("pipes.accounts.backends.boto3.client")
    def test_wrong_password_returns_none(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect username or password."}},
            "InitiateAuth",
        )
        result = self.backend.authenticate(
            self.request, username="cognito@example.com", password="WrongPass!"
        )
        self.assertIsNone(result)

    @patch("pipes.accounts.backends.boto3.client")
    def test_cognito_error_returns_none(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "UserNotFoundException", "Message": "User does not exist."}},
            "InitiateAuth",
        )
        result = self.backend.authenticate(
            self.request, username="nobody@example.com", password="Password1!"
        )
        self.assertIsNone(result)

    def test_get_user_returns_existing_user(self):
        user = User.objects.create_user(
            username="getuser@example.com", email="getuser@example.com"
        )
        result = self.backend.get_user(user.pk)
        self.assertEqual(result.pk, user.pk)

    def test_get_user_returns_none_for_missing_pk(self):
        result = self.backend.get_user(99999)
        self.assertIsNone(result)
```

Also add `from pipes.accounts.backends import CognitoAuthBackend` to the imports at the top of `tests.py`.

- [ ] **Step 2: Run the tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoAuthBackendTest --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'CognitoAuthBackend'`

- [ ] **Step 3: Implement CognitoAuthBackend**

Add the following to `pipes/accounts/backends.py` after the existing `InternalAuthBackend` class:

```python
import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib.auth.models import User


class CognitoAuthBackend:
    def authenticate(self, request, username=None, password=None, **kwargs):
        client = boto3.client("cognito-idp")
        try:
            response = client.initiate_auth(
                AuthFlow="USER_PASSWORD_AUTH",
                AuthParameters={
                    "USERNAME": username,
                    "PASSWORD": password,
                },
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
            )
        except ClientError:
            return None

        auth_result = response.get("AuthenticationResult")
        if not auth_result:
            return None

        request.session["_cognito_access_token"] = auth_result["AccessToken"]

        try:
            user = User.objects.get(email__iexact=username)
        except User.DoesNotExist:
            user = User(username=username, email=username, is_active=True)
            user.set_unusable_password()
            user.save()

        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoAuthBackendTest --settings pipes.settings.local
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Run the full accounts test suite to check for regressions**

```bash
docker compose exec app python manage.py test pipes.accounts --settings pipes.settings.local
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pipes/accounts/backends.py pipes/accounts/tests.py
git commit -m "feat: add CognitoAuthBackend with USER_PASSWORD_AUTH flow and auto-provisioning"
```

---

## Task 4: CognitoPasswordChangeForm

**Files:**
- Modify: `pipes/accounts/forms.py`
- Test: `pipes/accounts/tests.py`

**Interfaces:**
- Produces: `CognitoPasswordChangeForm` with fields `old_password`, `new_password1`, `new_password2`; validates `new_password1 == new_password2`

- [ ] **Step 1: Read the existing forms.py to understand structure**

```bash
docker compose exec app cat pipes/accounts/forms.py
```

- [ ] **Step 2: Write the failing test**

Add to `pipes/accounts/tests.py`:

```python
from pipes.accounts.forms import CognitoPasswordChangeForm


class CognitoPasswordChangeFormTest(TestCase):
    def _valid_data(self):
        return {
            "old_password": "OldPass1!",
            "new_password1": "NewPass2@",
            "new_password2": "NewPass2@",
        }

    def test_valid_form_is_valid(self):
        form = CognitoPasswordChangeForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_mismatched_passwords_invalid(self):
        data = self._valid_data()
        data["new_password2"] = "DifferentPass3#"
        form = CognitoPasswordChangeForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("new_password2", form.errors)

    def test_missing_old_password_invalid(self):
        data = self._valid_data()
        data["old_password"] = ""
        form = CognitoPasswordChangeForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("old_password", form.errors)
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoPasswordChangeFormTest --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'CognitoPasswordChangeForm'`

- [ ] **Step 4: Implement CognitoPasswordChangeForm**

Add to `pipes/accounts/forms.py`:

```python
from django import forms


class CognitoPasswordChangeForm(forms.Form):
    old_password = forms.CharField(
        label="Current Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    new_password1 = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get("new_password1")
        p2 = cleaned_data.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "The two password fields didn't match.")
        return cleaned_data
```

- [ ] **Step 5: Run the tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoPasswordChangeFormTest --settings pipes.settings.local
```

Expected: all 3 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pipes/accounts/forms.py pipes/accounts/tests.py
git commit -m "feat: add CognitoPasswordChangeForm"
```

---

## Task 5: CognitoPasswordChangeView

**Files:**
- Create: `pipes/accounts/views/CognitoPasswordChangeView.py`
- Modify: `pipes/accounts/views/__init__.py`
- Test: `pipes/accounts/tests.py`

**Interfaces:**
- Consumes: `CognitoPasswordChangeForm` from `pipes.accounts.forms`; `_cognito_access_token` from `request.session`
- Produces: `CognitoPasswordChangeView` — `LoginRequiredMixin + FormView`, template `password-change.html`, success_url `account_password_change`

- [ ] **Step 1: Write the failing tests**

Add to `pipes/accounts/tests.py`:

```python
from pipes.accounts.views import CognitoPasswordChangeView


class CognitoPasswordChangeViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="cogpwchange@example.com",
            email="cogpwchange@example.com",
            is_active=True,
        )
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["_cognito_access_token"] = "valid-access-token"
        session.save()

    @patch("pipes.accounts.views.CognitoPasswordChangeView.boto3.client")
    def test_valid_post_redirects_to_password_change(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.return_value = {}
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertRedirects(response, reverse("account_password_change"))

    @patch("pipes.accounts.views.CognitoPasswordChangeView.boto3.client")
    def test_valid_post_shows_success_message(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.return_value = {}
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
            follow=True,
        )
        msgs = list(response.context["messages"])
        self.assertTrue(any("success" in str(m.tags) for m in msgs))

    @patch("pipes.accounts.views.CognitoPasswordChangeView.boto3.client")
    def test_wrong_old_password_shows_form_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect username or password."}},
            "ChangePassword",
        )
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "WrongOldPass!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "old_password",
            "Incorrect password, or your session has expired — please log out and log in again.",
        )

    @patch("pipes.accounts.views.CognitoPasswordChangeView.boto3.client")
    def test_other_cognito_error_shows_generic_form_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.side_effect = ClientError(
            {"Error": {"Code": "InternalErrorException", "Message": "Internal error."}},
            "ChangePassword",
        )
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("__all__", response.context["form"].errors)

    def test_unauthenticated_user_is_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 302)
```

- [ ] **Step 2: Run the tests to verify they fail**

These tests will be wired to the URL in Task 7. For now just confirm import error:

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoPasswordChangeViewTest --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'CognitoPasswordChangeView'`

- [ ] **Step 3: Create CognitoPasswordChangeView.py**

Create `pipes/accounts/views/CognitoPasswordChangeView.py`:

```python
import boto3
from botocore.exceptions import ClientError
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic.edit import FormView

from pipes.accounts.forms import CognitoPasswordChangeForm


class CognitoPasswordChangeView(LoginRequiredMixin, FormView):
    template_name = "password-change.html"
    form_class = CognitoPasswordChangeForm
    success_url = reverse_lazy("account_password_change")

    def form_valid(self, form):
        access_token = self.request.session.get("_cognito_access_token")
        client = boto3.client("cognito-idp")
        try:
            client.change_password(
                AccessToken=access_token,
                PreviousPassword=form.cleaned_data["old_password"],
                ProposedPassword=form.cleaned_data["new_password1"],
            )
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code == "NotAuthorizedException":
                form.add_error(
                    "old_password",
                    "Incorrect password, or your session has expired — please log out and log in again.",
                )
            else:
                form.add_error(None, "An error occurred. Please try again.")
            return self.form_invalid(form)

        messages.success(self.request, "Your password has been updated successfully.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
```

- [ ] **Step 4: Export from views/__init__.py**

Add to `pipes/accounts/views/__init__.py`:

```python
from .CognitoPasswordChangeView import CognitoPasswordChangeView
```

- [ ] **Step 5: Run the tests to verify they pass (after URL wiring in Task 7)**

Skip running until Task 7 wires the URL. Note for Task 7.

- [ ] **Step 6: Commit**

```bash
git add pipes/accounts/views/CognitoPasswordChangeView.py pipes/accounts/views/__init__.py pipes/accounts/tests.py
git commit -m "feat: add CognitoPasswordChangeView"
```

---

## Task 6: CognitoLogoutView

**Files:**
- Create: `pipes/accounts/views/CognitoLogoutView.py`
- Modify: `pipes/accounts/views/__init__.py`
- Test: `pipes/accounts/tests.py`

**Interfaces:**
- Consumes: `_cognito_access_token` from `request.session`; extends `pipes.accounts.views.LogoutView`
- Produces: `CognitoLogoutView` — calls `global_sign_out` before delegating to parent `LogoutView.dispatch`

- [ ] **Step 1: Write the failing tests**

Add to `pipes/accounts/tests.py`:

```python
from pipes.accounts.views import CognitoLogoutView


class CognitoLogoutViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="coglogout@example.com",
            email="coglogout@example.com",
            is_active=True,
        )
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["_cognito_access_token"] = "valid-access-token"
        session.save()

    @patch("pipes.accounts.views.CognitoLogoutView.boto3.client")
    def test_logout_calls_global_sign_out(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        self.client.post(reverse("account_logout"))
        mock_cognito.global_sign_out.assert_called_once_with(AccessToken="valid-access-token")

    @patch("pipes.accounts.views.CognitoLogoutView.boto3.client")
    def test_logout_clears_django_session_even_if_cognito_fails(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.global_sign_out.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Token expired."}},
            "GlobalSignOut",
        )
        response = self.client.post(reverse("account_logout"))
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    @patch("pipes.accounts.views.CognitoLogoutView.boto3.client")
    def test_logout_without_token_does_not_call_cognito(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        session = self.client.session
        del session["_cognito_access_token"]
        session.save()
        self.client.post(reverse("account_logout"))
        mock_cognito.global_sign_out.assert_not_called()
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.accounts.tests.CognitoLogoutViewTest --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'CognitoLogoutView'`

- [ ] **Step 3: Create CognitoLogoutView.py**

Create `pipes/accounts/views/CognitoLogoutView.py`:

```python
import boto3
from botocore.exceptions import ClientError

from pipes.accounts.views.LogoutView import LogoutView


class CognitoLogoutView(LogoutView):
    def dispatch(self, request, *args, **kwargs):
        access_token = request.session.get("_cognito_access_token")
        if access_token:
            client = boto3.client("cognito-idp")
            try:
                client.global_sign_out(AccessToken=access_token)
            except ClientError:
                pass
        return super().dispatch(request, *args, **kwargs)
```

- [ ] **Step 4: Export from views/__init__.py**

Add to `pipes/accounts/views/__init__.py`:

```python
from .CognitoLogoutView import CognitoLogoutView
```

- [ ] **Step 5: Run the tests (after URL wiring in Task 7)**

Skip running until Task 7 wires the URL.

- [ ] **Step 6: Commit**

```bash
git add pipes/accounts/views/CognitoLogoutView.py pipes/accounts/views/__init__.py pipes/accounts/tests.py
git commit -m "feat: add CognitoLogoutView with global_sign_out before session clear"
```

---

## Task 7: URL wiring + run all Cognito tests

**Files:**
- Modify: `pipes/accounts/urls.py`

**Interfaces:**
- Consumes: `CognitoPasswordChangeView`, `CognitoLogoutView` from `pipes.accounts.views`
- Produces: `account_password_change` and `account_logout` URL names route to Cognito views when `PIPES_AUTH_BACKEND=COGNITO`

- [ ] **Step 1: Update urls.py**

Replace `pipes/accounts/urls.py` entirely:

```python
import os

from django.urls import path

from .views import (
    AccountView,
    ActivateView,
    CognitoLogoutView,
    CognitoPasswordChangeView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    RegisterConfirmView,
    RegisterView,
    TokenView,
)

_AUTH_BACKEND = os.environ.get("PIPES_AUTH_BACKEND", "DJANGO")

urlpatterns = [
    path("account/", AccountView.as_view(), name="account_detail"),
    path(
        "account/password-change/",
        CognitoPasswordChangeView.as_view() if _AUTH_BACKEND == "COGNITO" else PasswordChangeView.as_view(),
        name="account_password_change",
    ),
    path("account/token/", TokenView.as_view(), name="account_token"),
    path("account/login/", LoginView.as_view(), name="account_login"),
    path(
        "account/logout/",
        CognitoLogoutView.as_view() if _AUTH_BACKEND == "COGNITO" else LogoutView.as_view(),
        name="account_logout",
    ),
    path("account/register/", RegisterView.as_view(), name="account_register"),
    path("account/register/confirm/", RegisterConfirmView.as_view(), name="account_register_confirm"),
    path("account/activate/<uidb64>/<token>/", ActivateView.as_view(), name="account_activate"),
]
```

- [ ] **Step 2: Run the full accounts test suite**

```bash
docker compose exec app python manage.py test pipes.accounts --settings pipes.settings.local
```

Expected: all tests PASS including the new Cognito view tests.

- [ ] **Step 3: Commit**

```bash
git add pipes/accounts/urls.py
git commit -m "feat: wire Cognito views to URLs when PIPES_AUTH_BACKEND=COGNITO"
```

---

## Task 8: Run the complete test suite

Verify nothing is broken across the whole project.

- [ ] **Step 1: Run all tests**

```bash
docker compose exec app python manage.py test --settings pipes.settings.local
```

Expected: all tests PASS, zero errors.

- [ ] **Step 2: If any failures, investigate and fix before proceeding**
