from django.test import SimpleTestCase, override_settings

from pipes.notification.helpers.plan import controlled
from pipes.settings.base import _env_bool_default_true


class ControlledSettingTests(SimpleTestCase):
    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true(self):
        self.assertIs(controlled(), True)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_false(self):
        self.assertIs(controlled(), False)

    def test_parse(self):
        import os
        from unittest import mock
        for raw, expected in [('FALSE', False), ('false', False), ('0', False),
                              ('TRUE', True), ('true', True), ('garbage', True)]:
            with mock.patch.dict(os.environ, {'X_FLAG': raw}):
                self.assertIs(_env_bool_default_true('X_FLAG'), expected, raw)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('X_FLAG', None)
            self.assertIs(_env_bool_default_true('X_FLAG'), True)
