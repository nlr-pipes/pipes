from django.test import TestCase, override_settings


@override_settings(ALLOWED_HOSTS=['pipes.example.org'], SECURE_SSL_REDIRECT=True)
class HealthCheckMiddlewareTests(TestCase):
    """/health/ answers for a probe whatever its Host header and scheme; nothing else does."""

    def get(self, path, host, **extra):
        return self.client.get(path, HTTP_HOST=host, **extra)

    def test_an_alb_probe_with_the_target_ip_as_host_gets_200(self):
        response = self.get('/health/', '192.168.2.9:8000')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_a_container_probe_with_localhost_gets_200_and_no_https_redirect(self):
        self.assertEqual(self.get('/health/', 'localhost:8000').status_code, 200)

    def test_the_path_without_a_trailing_slash_is_answered_too(self):
        self.assertEqual(self.get('/health', 'localhost').status_code, 200)

    def test_head_is_answered_too(self):
        self.assertEqual(self.client.head('/health/', HTTP_HOST='10.0.0.5').status_code, 200)

    def test_any_other_path_still_rejects_an_unlisted_host(self):
        self.assertEqual(self.get('/', 'localhost:8000').status_code, 400)
        self.assertEqual(self.get('/health/x', '192.168.2.9').status_code, 400)

    def test_a_post_to_health_is_not_served_by_the_bypass(self):
        self.assertEqual(self.client.post('/health/', HTTP_HOST='192.168.2.9').status_code, 400)


@override_settings(ALLOWED_HOSTS=['pipes.example.org'])
class RejectedHostLogTests(TestCase):
    def test_a_rejected_host_is_logged_with_its_method_path_and_host(self):
        with self.assertLogs('pipes.middleware', level='WARNING') as logs:
            self.client.get('/some/path/', HTTP_HOST='localhost')
        line = logs.output[0]
        self.assertIn('GET /some/path/', line)
        self.assertIn("Host='localhost'", line)

    def test_an_allowed_host_logs_nothing(self):
        with self.assertNoLogs('pipes.middleware', level='WARNING'):
            self.client.get('/health/', HTTP_HOST='localhost')
            self.client.get('/', HTTP_HOST='pipes.example.org')
