from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.account.forms import RegistrationForm
from pipes.account.tokens import account_activation_token


class EmailSettingsTest(TestCase):
    def test_ses_backend_importable(self):
        import django_ses  # noqa: F401


class AuthBackendsSettingsTest(TestCase):
    def test_email_backend_in_authentication_backends(self):
        self.assertIn(
            "pipes.account.backends.EmailBackend",
            settings.AUTHENTICATION_BACKENDS,
        )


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

    def test_weak_password1_does_not_cause_password2_error(self):
        data = self._valid_data()
        data["password1"] = "password"   # fails Django validators
        data["password2"] = "password"   # matches password1
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)
        self.assertNotIn("password2", form.errors)
