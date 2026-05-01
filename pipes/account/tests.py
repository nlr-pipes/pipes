from django.conf import settings
from django.test import TestCase


class EmailSettingsTest(TestCase):
    def test_ses_backend_importable(self):
        import django_ses  # noqa: F401


class AuthBackendsSettingsTest(TestCase):
    def test_email_backend_in_authentication_backends(self):
        self.assertIn(
            "pipes.account.backends.EmailBackend",
            settings.AUTHENTICATION_BACKENDS,
        )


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
