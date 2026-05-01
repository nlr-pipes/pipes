from django.test import TestCase


class EmailSettingsTest(TestCase):
    def test_ses_backend_importable(self):
        import django_ses  # noqa: F401


from django.conf import settings


class AuthBackendsSettingsTest(TestCase):
    def test_email_backend_in_authentication_backends(self):
        self.assertIn(
            "pipes.account.backends.EmailBackend",
            settings.AUTHENTICATION_BACKENDS,
        )
