# User Registration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add self-service email-based user registration with email-activation to PIPES, using Django's built-in `User` model and AWS SES for transactional email.

**Architecture:** New accounts are created with `is_active=False` and activated via a tokenized link sent to the user's email address. Login credential is changed from username to email via a custom `EmailBackend`. All production email goes through `django-ses` (`SESv2EmailBackend`); local dev overrides to the console backend (already set in `settings/local.py`).

**Tech Stack:** Django 5.x, `django-ses` ≥3.0 (`SESv2EmailBackend`), Django's built-in `PasswordResetTokenGenerator`, Bootstrap 5, `pipes/accounts` app.

---

## File Map

| Action | Path | Responsibility |
|---|---|---|
| Modify | `requirements.txt` | Add `django-ses>=3.0` |
| Modify | `pipes/settings/base.py` | `EMAIL_BACKEND`, AWS SES settings, `AUTHENTICATION_BACKENDS` |
| Create | `pipes/account/backends.py` | `EmailBackend` — authenticate by `User.email` field |
| Create | `pipes/account/tokens.py` | `AccountActivationTokenGenerator` |
| Create | `pipes/account/forms.py` | `RegistrationForm` — email + password1/password2 |
| Create | `pipes/account/views/RegisterView.py` | Registration FormView |
| Create | `pipes/account/views/RegisterConfirmView.py` | "Check your inbox" TemplateView |
| Create | `pipes/account/views/ActivateView.py` | Activation link handler |
| Modify | `pipes/account/views/__init__.py` | Export new views |
| Modify | `pipes/account/urls.py` | Wire `/account/register/`, `/account/register/confirm/`, and `/account/activate/<uidb64>/<token>/` |
| Create | `pipes/account/templates/register.html` | Registration form page |
| Create | `pipes/account/templates/register-confirm.html` | "Check your inbox" confirmation page |
| Create | `pipes/account/templates/activation-invalid.html` | Invalid/expired token error page |
| Create | `pipes/account/templates/activation-email-subject.txt` | Email subject line |
| Create | `pipes/account/templates/activation-email-body.txt` | Email body with activation link |
| Modify | `pipes/account/templates/login.html` | Change label/input from "Username" to "Email", add register link |
| Create | `pipes/account/tests.py` | Unit + integration tests for the whole flow |

---

### Task 1: Add django-ses dependency

**Files:**
- Modify: `requirements.txt`

- [x] **Step 1.1: Add the package**

Open `requirements.txt` and append one line so the file reads:

```
wagtail==7.2.1
psycopg[binary]==3.3.1
pydantic[email]==2.12.5
djangorestframework==3.16.1
python-dateutil==2.9.0
drf-spectacular==0.29.0
django-ses>=3.0
```

- [x] **Step 1.2: Verify package installs inside the Django container**

```bash
docker compose exec django pip install django-ses
```

Expected: `Successfully installed django-ses-X.X.X` (or "already satisfied").

- [x] **Step 1.3: Commit**

```bash
git add requirements.txt
git commit -m "feat: add django-ses dependency for SES email"
```

---

### Task 2: Configure settings

**Files:**
- Modify: `pipes/settings/base.py`

- [x] **Step 2.1: Write a failing import test first**

Create `pipes/account/tests.py`:

```python
from django.test import TestCase


class EmailSettingsTest(TestCase):
    def test_ses_backend_importable(self):
        import django_ses  # noqa: F401
```

- [x] **Step 2.2: Run it to confirm it passes (package is installed)**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.EmailSettingsTest --settings pipes.settings.local -v 2
```

Expected: `OK` (1 test).

- [x] **Step 2.3: Add email and auth-backend settings to `pipes/settings/base.py`**

Append the following block at the end of `pipes/settings/base.py` (after the `SPECTACULAR_SETTINGS` block):

```python
# Email — AWS SES v2
EMAIL_BACKEND = "django_ses.SESv2EmailBackend"
AWS_SES_REGION_NAME = os.environ.get("AWS_SES_REGION_NAME", "us-east-1")
AWS_SES_REGION_ENDPOINT = f"email.{AWS_SES_REGION_NAME}.amazonaws.com"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL")

# Authentication backends — email-based login
AUTHENTICATION_BACKENDS = [
    "pipes.accounts.backends.EmailBackend",
    "django.contrib.auth.backends.ModelBackend",
]
```

Note: `settings/local.py` already overrides `EMAIL_BACKEND` to the console backend — no change needed there.

- [x] **Step 2.4: Write a failing test verifying the authentication backends setting**

Add to `pipes/account/tests.py`:

```python
from django.conf import settings


class AuthBackendsSettingsTest(TestCase):
    def test_email_backend_in_authentication_backends(self):
        self.assertIn(
            "pipes.accounts.backends.EmailBackend",
            settings.AUTHENTICATION_BACKENDS,
        )
```

- [x] **Step 2.5: Run — expect FAIL (backend module doesn't exist yet)**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.AuthBackendsSettingsTest --settings pipes.settings.local -v 2
```

Expected: `ImproperlyConfigured` or `ModuleNotFoundError` because `pipes.accounts.backends` doesn't exist.

- [x] **Step 2.6: Commit settings changes**

```bash
git add pipes/settings/base.py pipes/account/tests.py
git commit -m "feat: configure SES v2 email backend and authentication backends in settings"
```

---

### Task 3: Email authentication backend

**Files:**
- Create: `pipes/account/backends.py`

- [x] **Step 3.1: Write the failing test first**

Add to `pipes/account/tests.py`:

```python
from django.contrib.auth import authenticate
from django.contrib.auth.models import User


class EmailBackendTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="test@example.com",
            email="test@example.com",
            password="testpass123!",
            is_active=True,
        )

    def test_authenticate_with_valid_email_and_password(self):
        user = authenticate(username="test@example.com", password="testpass123!")
        self.assertIsNotNone(user)
        self.assertEqual(user.pk, self.user.pk)

    def test_authenticate_with_wrong_password_returns_none(self):
        user = authenticate(username="test@example.com", password="wrongpassword")
        self.assertIsNone(user)

    def test_authenticate_with_unknown_email_returns_none(self):
        user = authenticate(username="nobody@example.com", password="testpass123!")
        self.assertIsNone(user)

    def test_inactive_user_cannot_authenticate(self):
        self.user.is_active = False
        self.user.save()
        user = authenticate(username="test@example.com", password="testpass123!")
        self.assertIsNone(user)
```

- [x] **Step 3.2: Run tests — expect FAIL**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.EmailBackendTest --settings pipes.settings.local -v 2
```

Expected: `ModuleNotFoundError: No module named 'pipes.accounts.backends'`.

- [x] **Step 3.3: Create `pipes/account/backends.py`**

```python
from django.contrib.auth.models import User


class EmailBackend:
    def authenticate(self, request, username=None, password=None, **kwargs):
        try:
            user = User.objects.get(email=username)
        except User.DoesNotExist:
            return None
        if user.check_password(password) and user.is_active:
            return user
        return None

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
```

- [x] **Step 3.4: Run tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.EmailBackendTest pipes.accounts.tests.AuthBackendsSettingsTest --settings pipes.settings.local -v 2
```

Expected: `OK` (5 tests).

- [x] **Step 3.5: Commit**

```bash
git add pipes/account/backends.py pipes/account/tests.py
git commit -m "feat: add EmailBackend for email-based authentication"
```

---

### Task 4: Activation token generator

**Files:**
- Create: `pipes/account/tokens.py`

- [x] **Step 4.1: Write the failing test first**

Add to `pipes/account/tests.py`:

```python
from pipes.accounts.tokens import account_activation_token


class TokenGeneratorTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="token@example.com",
            email="token@example.com",
            password="testpass123!",
            is_active=False,
        )

    def test_token_is_valid_for_inactive_user(self):
        token = account_activation_token.make_token(self.user)
        self.assertTrue(account_activation_token.check_token(self.user, token))

    def test_token_is_invalid_after_activation(self):
        token = account_activation_token.make_token(self.user)
        self.user.is_active = True
        self.user.save()
        self.assertFalse(account_activation_token.check_token(self.user, token))

    def test_tampered_token_is_invalid(self):
        token = account_activation_token.make_token(self.user)
        self.assertFalse(account_activation_token.check_token(self.user, token + "x"))
```

- [x] **Step 4.2: Run — expect FAIL**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.TokenGeneratorTest --settings pipes.settings.local -v 2
```

Expected: `ImportError: cannot import name 'account_activation_token'`.

- [x] **Step 4.3: Create `pipes/account/tokens.py`**

`_make_hash_value` includes `user.pk`, `user.is_active`, and `user.date_joined` so the token is invalidated once `is_active` changes after activation.

```python
from django.contrib.auth.tokens import PasswordResetTokenGenerator


class AccountActivationTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{timestamp}{user.is_active}{user.date_joined}"


account_activation_token = AccountActivationTokenGenerator()
```

- [x] **Step 4.4: Run tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.TokenGeneratorTest --settings pipes.settings.local -v 2
```

Expected: `OK` (3 tests).

- [x] **Step 4.5: Commit**

```bash
git add pipes/account/tokens.py pipes/account/tests.py
git commit -m "feat: add AccountActivationTokenGenerator for email activation"
```

---

### Task 5: Registration form

**Files:**
- Create: `pipes/account/forms.py`

- [x] **Step 5.1: Write failing tests first**

Add to `pipes/account/tests.py`:

```python
from pipes.accounts.forms import RegistrationForm


class RegistrationFormTest(TestCase):
    def _valid_data(self, email="new@example.com"):
        return {"email": email, "password1": "StrongPass1!", "password2": "StrongPass1!"}

    def test_valid_form_saves_inactive_user(self):
        form = RegistrationForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, "new@example.com")
        self.assertEqual(user.username, "new@example.com")

    def test_password_mismatch_is_invalid(self):
        data = self._valid_data()
        data["password2"] = "DifferentPass1!"
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_duplicate_email_is_invalid(self):
        User.objects.create_user(
            username="existing@example.com",
            email="existing@example.com",
            password="pass",
        )
        form = RegistrationForm(data=self._valid_data(email="existing@example.com"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_invalid_email_format_is_invalid(self):
        form = RegistrationForm(data=self._valid_data(email="not-an-email"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_weak_password_fails_django_validators(self):
        data = self._valid_data()
        data["password1"] = "password"
        data["password2"] = "password"
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)
```

- [x] **Step 5.2: Run — expect FAIL**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegistrationFormTest --settings pipes.settings.local -v 2
```

Expected: `ImportError: cannot import name 'RegistrationForm'`.

- [x] **Step 5.3: Create `pipes/account/forms.py`**

```python
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


class RegistrationForm(forms.Form):
    email = forms.EmailField(max_length=150, label="Email")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean_password1(self):
        password = self.cleaned_data.get("password1")
        if password:
            validate_password(password)
        return password

    def clean_password2(self):
        p1 = self.cleaned_data.get("password1")
        p2 = self.cleaned_data.get("password2")
        if p1 and p2 and p1 != p2:
            raise ValidationError("The two passwords do not match.")
        return p2

    def save(self):
        email = self.cleaned_data["email"]
        password = self.cleaned_data["password1"]
        return User.objects.create_user(
            username=email,
            email=email,
            password=password,
            is_active=False,
        )
```

- [x] **Step 5.4: Run tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegistrationFormTest --settings pipes.settings.local -v 2
```

Expected: `OK` (5 tests).

- [x] **Step 5.5: Commit**

```bash
git add pipes/account/forms.py pipes/account/tests.py
git commit -m "feat: add RegistrationForm with email uniqueness and password validation"
```

---

### Task 6: Email templates

**Files:**
- Create: `pipes/account/templates/activation-email-subject.txt`
- Create: `pipes/account/templates/activation-email-body.txt`

- [x] **Step 6.1: Create `pipes/account/templates/activation-email-subject.txt`**

The file must be a single line with no trailing newline (extra newlines break email subject headers):

```
Activate your PIPES account
```

- [x] **Step 6.2: Create `pipes/account/templates/activation-email-body.txt`**

```
Hello,

Thank you for registering with PIPES. Please click the link below to activate your account:

{{ protocol }}://{{ domain }}{% url 'account_activate' uidb64=uid token=token %}

This link will expire in {{ expiry_days }} days.

If you did not register for PIPES, you can safely ignore this email.

— The PIPES Team
```

- [x] **Step 6.3: Commit**

```bash
git add pipes/account/templates/activation-email-subject.txt pipes/account/templates/activation-email-body.txt
git commit -m "feat: add activation email templates"
```

---

### Task 7: Registration and confirm views + URLs

**Files:**
- Create: `pipes/account/views/RegisterView.py`
- Create: `pipes/account/views/RegisterConfirmView.py`
- Create: `pipes/account/views/ActivateView.py` (stub — real implementation in Task 8)
- Modify: `pipes/account/views/__init__.py`
- Modify: `pipes/account/urls.py`

- [x] **Step 7.1: Write failing tests first**

Add to `pipes/account/tests.py`:

```python
from django.core import mail
from django.urls import reverse


class RegisterViewTest(TestCase):
    def test_get_registration_page_returns_200(self):
        response = self.client.get(reverse("account_register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register")

    def test_post_valid_data_creates_inactive_user_and_sends_email(self):
        response = self.client.post(
            reverse("account_register"),
            {"email": "newuser@example.com", "password1": "StrongPass1!", "password2": "StrongPass1!"},
        )
        self.assertRedirects(response, reverse("account_register_confirm"))
        user = User.objects.get(email="newuser@example.com")
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("newuser@example.com", mail.outbox[0].to)
        self.assertIn("/account/activate/", mail.outbox[0].body)

    def test_post_duplicate_email_shows_form_error(self):
        User.objects.create_user(username="dup@example.com", email="dup@example.com", password="pass")
        response = self.client.post(
            reverse("account_register"),
            {"email": "dup@example.com", "password1": "StrongPass1!", "password2": "StrongPass1!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "An account with this email address already exists.",
        )
```

- [x] **Step 7.2: Run — expect FAIL (URLs not wired yet)**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegisterViewTest --settings pipes.settings.local -v 2
```

Expected: `NoReverseMatch: Reverse for 'account_register' not found`.

- [x] **Step 7.3: Create `pipes/account/views/RegisterView.py`**

```python
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic.edit import FormView

from pipes.accounts.forms import RegistrationForm
from pipes.accounts.tokens import account_activation_token


class RegisterView(FormView):
    template_name = "register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("account_register_confirm")

    def form_valid(self, form):
        user = form.save()
        self._send_activation_email(user)
        return super().form_valid(form)

    def _send_activation_email(self, user):
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        protocol = "https" if self.request.is_secure() else "http"
        domain = self.request.get_host()
        context = {
            "uid": uid,
            "token": token,
            "protocol": protocol,
            "domain": domain,
            "expiry_days": 3,
        }
        subject = render_to_string("activation-email-subject.txt", context).strip()
        body = render_to_string("activation-email-body.txt", context)
        send_mail(subject, body, None, [user.email])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_toggle_icon_hidden"] = True
        context["left_sidebar_collapsed"] = True
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
```

- [x] **Step 7.4: Create `pipes/account/views/RegisterConfirmView.py`**

```python
from django.views.generic import TemplateView


class RegisterConfirmView(TemplateView):
    template_name = "register-confirm.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_toggle_icon_hidden"] = True
        context["left_sidebar_collapsed"] = True
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
```

- [x] **Step 7.5: Create stub `pipes/account/views/ActivateView.py`**

(Real implementation in Task 8 — stub prevents import errors.)

```python
from django.http import HttpResponse
from django.views import View


class ActivateView(View):
    def get(self, request, uidb64, token):
        return HttpResponse("stub")
```

- [x] **Step 7.6: Update `pipes/account/views/__init__.py`**

Replace the entire file with:

```python
from .AccountView import AccountView
from .ActivateView import ActivateView
from .LoginView import LoginView
from .LogoutView import LogoutView
from .PasswordChangeView import PasswordChangeView
from .RegisterConfirmView import RegisterConfirmView
from .RegisterView import RegisterView
from .TokenView import TokenView
```

- [x] **Step 7.7: Update `pipes/account/urls.py`**

Replace the entire file with:

```python
from django.urls import path

from .views import AccountView, ActivateView, LoginView, LogoutView, PasswordChangeView, RegisterConfirmView, RegisterView, TokenView


urlpatterns = [
    path("account/", AccountView.as_view(), name="account_detail"),
    path("account/password-change/", PasswordChangeView.as_view(), name="account_password_change"),
    path("account/token/", TokenView.as_view(), name="account_token"),
    path("account/login/", LoginView.as_view(), name="account_login"),
    path("account/logout/", LogoutView.as_view(), name="account_logout"),
    path("account/register/", RegisterView.as_view(), name="account_register"),
    path("account/register/confirm/", RegisterConfirmView.as_view(), name="account_register_confirm"),
    path("account/activate/<uidb64>/<token>/", ActivateView.as_view(), name="account_activate"),
]
```

- [x] **Step 7.8: Run tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegisterViewTest --settings pipes.settings.local -v 2
```

Expected: `OK` (3 tests).

- [x] **Step 7.9: Commit**

```bash
git add pipes/account/views/RegisterView.py pipes/account/views/RegisterConfirmView.py pipes/account/views/ActivateView.py pipes/account/views/__init__.py pipes/account/urls.py pipes/account/tests.py
git commit -m "feat: add RegisterView, RegisterConfirmView, and wire registration URLs"
```

---

### Task 8: Activation view

**Files:**
- Modify: `pipes/account/views/ActivateView.py`

- [x] **Step 8.1: Write failing tests first**

Add to `pipes/account/tests.py`:

```python
from pipes.accounts.tokens import account_activation_token
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


class ActivateViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="activate@example.com",
            email="activate@example.com",
            password="testpass123!",
            is_active=False,
        )
        self.uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        self.token = account_activation_token.make_token(self.user)

    def test_valid_link_activates_user_and_redirects_to_login(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": self.token})
        )
        self.assertRedirects(response, reverse("account_login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_invalid_token_shows_error_page(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": "bad-token"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid")

    def test_invalid_uid_shows_error_page(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": "invalidu==", "token": self.token})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid")

    def test_already_active_user_redirects_to_login(self):
        self.user.is_active = True
        self.user.save()
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": self.token})
        )
        self.assertRedirects(response, reverse("account_login"))
```

- [x] **Step 8.2: Run — expect FAIL (stub returns 200 "stub", not redirects)**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.ActivateViewTest --settings pipes.settings.local -v 2
```

Expected: multiple failures (redirects not happening, "invalid" not in response body).

- [x] **Step 8.3: Replace the stub with the real `ActivateView`**

Replace `pipes/account/views/ActivateView.py` entirely:

```python
from django.contrib import messages
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views import View

from pipes.accounts.tokens import account_activation_token


class ActivateView(View):
    def get(self, request, uidb64, token):
        user = self._get_user(uidb64)
        if user is None:
            return render(request, "activation-invalid.html", {"reason": "invalid"})

        if user.is_active:
            messages.info(request, "Your account is already active. Please log in.")
            return redirect("account_login")

        if not account_activation_token.check_token(user, token):
            return render(request, "activation-invalid.html", {"reason": "invalid"})

        user.is_active = True
        user.save()
        messages.success(request, "Your account has been activated. You can now log in.")
        return redirect("account_login")

    def _get_user(self, uidb64):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            return User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return None
```

- [x] **Step 8.4: Run tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.ActivateViewTest --settings pipes.settings.local -v 2
```

Expected: `OK` (4 tests).

- [x] **Step 8.5: Commit**

```bash
git add pipes/account/views/ActivateView.py pipes/account/tests.py
git commit -m "feat: add ActivateView for email-based account activation"
```

---

### Task 9: Web templates and login page update

**Files:**
- Create: `pipes/account/templates/register.html`
- Create: `pipes/account/templates/register-confirm.html`
- Create: `pipes/account/templates/activation-invalid.html`
- Modify: `pipes/account/templates/login.html`

- [x] **Step 9.1: Write failing template tests**

Add to `pipes/account/tests.py`:

```python
class RegisterTemplateTest(TestCase):
    def test_register_page_has_email_input(self):
        response = self.client.get(reverse("account_register"))
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'type="email"')

    def test_login_page_shows_email_label_not_username(self):
        response = self.client.get(reverse("account_login"))
        self.assertContains(response, "Email")
        self.assertNotContains(response, ">Username<")


class LoginViewTest(TestCase):
    def test_inactive_user_login_is_rejected(self):
        User.objects.create_user(
            username="inactive@example.com",
            email="inactive@example.com",
            password="StrongPass1!",
            is_active=False,
        )
        response = self.client.post(
            reverse("account_login"),
            {"username": "inactive@example.com", "password": "StrongPass1!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
```

- [x] **Step 9.2: Run — expect FAIL**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegisterTemplateTest pipes.accounts.tests.LoginViewTest --settings pipes.settings.local -v 2
```

Expected: `TemplateDoesNotExist: register.html` and label assertion failure.

- [x] **Step 9.3: Create `pipes/account/templates/register.html`**

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Register | PIPES{% endblock title %}

{% block content %}
<div class="container content">
  <div class="row justify-content-center">
    <div class="col-md-6 col-lg-5">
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
              <label for="id_email" class="form-label">Email</label>
              <input type="email" class="form-control{% if form.email.errors %} is-invalid{% endif %}"
                     id="id_email" name="email"
                     value="{{ form.email.value|default_if_none:'' }}" required maxlength="150" />
              {% if form.email.errors %}
                <div class="invalid-feedback">{{ form.email.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_password1" class="form-label">Password</label>
              <input type="password" class="form-control{% if form.password1.errors %} is-invalid{% endif %}"
                     id="id_password1" name="password1" required />
              {% if form.password1.errors %}
                <div class="invalid-feedback">{{ form.password1.errors|join:" " }}</div>
              {% endif %}
            </div>
            <div class="mb-3">
              <label for="id_password2" class="form-label">Confirm Password</label>
              <input type="password" class="form-control{% if form.password2.errors %} is-invalid{% endif %}"
                     id="id_password2" name="password2" required />
              {% if form.password2.errors %}
                <div class="invalid-feedback">{{ form.password2.errors|join:" " }}</div>
              {% endif %}
            </div>
            <button type="submit" class="btn w-100" style="background-color: #7DA544; color: white;">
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

- [x] **Step 9.4: Create `pipes/account/templates/register-confirm.html`**

```html
{% extends "base.html" %}

{% block title %}Check Your Inbox | PIPES{% endblock title %}

{% block content %}
<div class="container content">
  <div class="row justify-content-center">
    <div class="col-md-6 col-lg-5">
      <div class="card mt-5 border-0">
        <div class="card-header bg-transparent border-0 text-center">
          <h3 class="mb-0">Check Your Inbox</h3>
        </div>
        <div class="card-body text-center">
          <p class="mb-4">
            We've sent an activation link to your email address.<br />
            Click the link in the email to activate your account.
          </p>
          <p class="text-muted small">Didn't receive the email? Check your spam folder.</p>
          <a href="{% url 'account_login' %}" class="btn btn-link">Back to Login</a>
        </div>
      </div>
    </div>
  </div>
</div>
{% endblock content %}
```

- [x] **Step 9.5: Create `pipes/account/templates/activation-invalid.html`**

```html
{% extends "base.html" %}

{% block title %}Activation Link Invalid | PIPES{% endblock title %}

{% block content %}
<div class="container content">
  <div class="row justify-content-center">
    <div class="col-md-6 col-lg-5">
      <div class="card mt-5 border-0">
        <div class="card-header bg-transparent border-0 text-center">
          <h3 class="mb-0">Activation Link Invalid</h3>
        </div>
        <div class="card-body text-center">
          <p class="mb-4">
            This activation link is invalid or has expired.<br />
            Please register again to receive a new activation email.
          </p>
          <a href="{% url 'account_register' %}" class="btn" style="background-color: #7DA544; color: white;">
            Register Again
          </a>
        </div>
      </div>
    </div>
  </div>
</div>
{% endblock content %}
```

- [x] **Step 9.6: Update `pipes/account/templates/login.html` — change Username to Email and add register link**

Replace lines 29–33 (the label + input for username):

Old:
```html
              <label for="username" class="form-label">
                Username
              </label>
              <input type="text" class="form-control" id="username" name="username" required />
```

New:
```html
              <label for="username" class="form-label">
                Email
              </label>
              <input type="email" class="form-control" id="username" name="username" required />
```

Note: `name="username"` stays unchanged — Django's `AuthenticationForm` always uses that field name; `EmailBackend` receives it as the `username` kwarg.

After the closing `</button>` tag, add a register link:

```html
              <div class="text-center mt-3">
                <small>Don't have an account? <a href="{% url 'account_register' %}">Register</a></small>
              </div>
```

- [x] **Step 9.7: Run template tests — expect PASS**

```bash
docker compose exec django python manage.py test pipes.accounts.tests.RegisterTemplateTest pipes.accounts.tests.LoginViewTest --settings pipes.settings.local -v 2
```

Expected: `OK` (3 tests).

- [x] **Step 9.8: Commit**

```bash
git add pipes/account/templates/ pipes/account/tests.py
git commit -m "feat: add registration and activation templates, update login to use email"
```

---

### Task 10: System check and full suite

**Files:** (verification only — no new files)

- [x] **Step 10.1: Run Django system check**

```bash
docker compose exec django python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [x] **Step 10.2: Run full account test suite**

```bash
docker compose exec django python manage.py test pipes.accounts --settings pipes.settings.local -v 2
```

Expected: `OK` — all tests pass (EmailSettingsTest, AuthBackendsSettingsTest, EmailBackendTest, TokenGeneratorTest, RegistrationFormTest, RegisterViewTest, ActivateViewTest, RegisterTemplateTest, LoginViewTest).

- [x] **Step 10.3: Manual smoke test (end-to-end)**

With the dev server running (`docker compose up`):

1. Go to `http://localhost:8000/account/register/`
2. Submit a new email + password — confirm the "Check Your Inbox" confirmation page appears
3. In the terminal running Docker, find the console email output (look for `Content-Type: text/plain`)
4. Copy the activation URL from the console and paste it in your browser
5. Confirm you're redirected to `/account/login/` with a success message
6. Log in with the email and password — confirm login succeeds and you're redirected to `/`
7. Open a private window, register a second account but do NOT click the activation link — confirm that attempting to log in is rejected

- [x] **Step 10.4: Final commit**

```bash
git add -p  # stage any final tweaks
git commit -m "feat: complete user registration with email activation and SES v2 email backend"
```
