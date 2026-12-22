from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, override_settings

from pipes.notification.helpers.plan import ALL, CHOOSE, NONE, recipient_mode

User = get_user_model()


def user(superuser=False, active=True):
    return User(username='u', email='u@x.org', is_superuser=superuser, is_active=active)


class RecipientModeTests(SimpleTestCase):
    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_emails_everyone_for_every_user(self):
        for u in (user(), user(True)):
            self.assertEqual(recipient_mode(u), ALL)

    def test_other_environments_let_only_a_superuser_choose(self):
        for env in ('local', 'dev', 'stage', 'anything-else', ''):
            with override_settings(PIPES_ENVIRONMENT=env):
                self.assertEqual(recipient_mode(user(True)), CHOOSE, env)
                self.assertEqual(recipient_mode(user()), NONE, env)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_an_inactive_superuser_and_an_anonymous_user_choose_nothing(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertEqual(recipient_mode(user(True, active=False)), NONE)
        self.assertEqual(recipient_mode(AnonymousUser()), NONE)

    def test_the_controlled_setting_is_gone(self):
        from django.conf import settings
        self.assertFalse(hasattr(settings, 'PIPES_NOTIFICATION_CONTROLLED'))
