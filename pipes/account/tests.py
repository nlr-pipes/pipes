from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.test import TestCase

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
