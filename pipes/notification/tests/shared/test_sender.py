from django.test import SimpleTestCase

from pipes.notification.helpers.shared.sender import fail_safe


class FailSafeTests(SimpleTestCase):
    def test_returns_wrapped_value(self):
        @fail_safe(lambda x: f'thing {x}')
        def send(x):
            return True

        self.assertIs(send(1), True)

    def test_exception_returns_false(self):
        @fail_safe(lambda x: f'thing {x}')
        def send(x):
            raise RuntimeError('boom')

        self.assertIs(send(1), False)

    def test_logs_description(self):
        @fail_safe(lambda x: f'thing {x}')
        def send(x):
            raise RuntimeError('boom')

        with self.assertLogs('pipes.notification.helpers.shared.sender', level='ERROR') as logs:
            send(7)
        self.assertIn('thing 7', logs.output[0])

    def test_describe_failure_still_returns_false(self):
        def bad_describe(x):
            raise ValueError('no description')

        @fail_safe(bad_describe)
        def send(x):
            raise RuntimeError('boom')

        self.assertIs(send(1), False)
