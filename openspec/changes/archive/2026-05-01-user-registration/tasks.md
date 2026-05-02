## 1. Dependencies & Settings

- [ ] 1.1 Add `django-ses` to `requirements.txt` (latest version, e.g. `django-ses>=3.5`)
- [ ] 1.2 Add `EMAIL_BACKEND`, `AWS_SES_REGION_NAME`, `AWS_SES_REGION_ENDPOINT`, and `DEFAULT_FROM_EMAIL` settings to `pipes/settings/base.py` (values read from env vars)
- [ ] 1.3 Override `EMAIL_BACKEND` to `django.core.mail.backends.console.EmailBackend` in `pipes/settings/local.py`
- [ ] 1.4 Add `AUTHENTICATION_BACKENDS` to `pipes/settings/base.py` listing `pipes.account.backends.EmailBackend` (and Django's default as fallback)

## 2. Email Authentication Backend

- [ ] 2.1 Create `pipes/account/backends.py` with `EmailBackend` class that looks up `User` by `email` field and validates password via `user.check_password()`
- [ ] 2.2 Ensure `EmailBackend.authenticate()` returns `None` (not an exception) for unknown emails or wrong passwords

## 3. Activation Token Generator

- [ ] 3.1 Add `AccountActivationTokenGenerator` class (subclassing `PasswordResetTokenGenerator`) to `pipes/account/tokens.py`
- [ ] 3.2 Override `_make_hash_value()` to include `user.pk`, `user.is_active`, and `user.date_joined` so the token is invalidated after activation

## 4. Registration Form

- [ ] 4.1 Create `pipes/account/forms.py` with `RegistrationForm` containing `email`, `password1`, and `password2` fields
- [ ] 4.2 Add `clean_email()` validator that raises `ValidationError` if a `User` with that email already exists
- [ ] 4.3 Add `clean()` / `clean_password2()` to verify `password1 == password2`
- [ ] 4.4 Apply Django's `validate_password()` to `password1` in the form clean method
- [ ] 4.5 Add `save()` method that creates `User(username=email, email=email, is_active=False)` and calls `user.set_password(password1)`

## 5. Registration & Activation Views

- [ ] 5.1 Create `pipes/account/views/RegisterView.py` with a `RegisterView` (FormView) that renders the registration form and on valid submission: saves the user, sends the activation email, and redirects to a "check your inbox" confirmation page
- [ ] 5.2 Create `pipes/account/views/ActivateView.py` with an `ActivateView` (View) that decodes `uidb64`, looks up the user, validates the token, sets `is_active=True`, saves, and redirects to login with a success message; handles invalid/expired tokens gracefully
- [ ] 5.3 Export new views from `pipes/account/views/__init__.py`

## 6. Email Templates

- [ ] 6.1 Create `pipes/account/templates/activation-email-subject.txt` with a one-line subject (no newlines)
- [ ] 6.2 Create `pipes/account/templates/activation-email-body.txt` with plain-text email body containing the full activation URL
- [ ] 6.3 (Optional) Create `pipes/account/templates/activation-email-body.html` for an HTML version of the activation email

## 7. Web Templates

- [ ] 7.1 Create `pipes/account/templates/register.html` — registration form page styled consistently with `login.html` (Bootstrap 5 card layout, green submit button)
- [ ] 7.2 Create `pipes/account/templates/register-confirm.html` — confirmation page shown after successful registration ("Check your inbox")
- [ ] 7.3 Create `pipes/account/templates/activation-invalid.html` — error page shown for invalid/expired activation links
- [ ] 7.4 Update `pipes/account/templates/login.html` — change label and placeholder from "Username" to "Email", change input `type` to `email`

## 8. URL Configuration

- [ ] 8.1 Add `path('account/register/', RegisterView.as_view(), name='account_register')` to `pipes/account/urls.py`
- [ ] 8.2 Add `path('account/activate/<uidb64>/<token>/', ActivateView.as_view(), name='account_activate')` to `pipes/account/urls.py`

## 9. Verification

- [ ] 9.1 Run `python manage.py check --settings pipes.settings.local` to confirm no configuration errors
- [ ] 9.2 Manually test full registration flow end-to-end: register → check console email → click activation link → log in with email credentials
- [ ] 9.3 Verify inactive user cannot log in before activation
- [ ] 9.4 Verify invalid/expired token shows error page (test with a tampered URL)
- [ ] 9.5 Verify duplicate email registration returns a form validation error
