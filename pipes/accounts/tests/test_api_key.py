import hashlib

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, TestCase
from django.urls import reverse
from rest_framework.exceptions import AuthenticationFailed

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.accounts.models import APIKeyModel
from pipes.domain.models import Entity


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


class APIKeyModelTest(TestCase):
    def setUp(self):
        self.user = make_user('alice')

    def test_generate_returns_model_and_raw_key(self):
        api_key, raw_key = APIKeyModel.generate(self.user)
        self.assertIsNotNone(api_key.pk)
        self.assertTrue(raw_key.startswith('psk-'))
        self.assertEqual(len(raw_key), 44)  # 'psk-' (4) + token_urlsafe(30) (~40 chars)

    def test_generate_stores_hash_not_raw_key(self):
        api_key, raw_key = APIKeyModel.generate(self.user)
        expected_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        self.assertEqual(api_key.key_hash, expected_hash)
        self.assertNotEqual(api_key.key_hash, raw_key)

    def test_generate_stores_prefix(self):
        api_key, raw_key = APIKeyModel.generate(self.user)
        self.assertEqual(api_key.prefix, raw_key[:12])

    def test_generate_revokes_existing_key(self):
        api_key1, _ = APIKeyModel.generate(self.user)
        api_key2, _ = APIKeyModel.generate(self.user)
        self.assertFalse(APIKeyModel.objects.filter(pk=api_key1.pk).exists())
        self.assertEqual(APIKeyModel.objects.filter(user=self.user).count(), 1)

    def test_one_key_per_user(self):
        APIKeyModel.generate(self.user)
        APIKeyModel.generate(self.user)
        self.assertEqual(APIKeyModel.objects.count(), 1)

    def test_cascade_delete_with_user(self):
        APIKeyModel.generate(self.user)
        self.user.delete()
        self.assertEqual(APIKeyModel.objects.count(), 0)

    def test_last_used_at_initially_null(self):
        api_key, _ = APIKeyModel.generate(self.user)
        self.assertIsNone(api_key.last_used_at)


class APIKeyAuthenticationTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = make_user('bob')
        self.api_key, self.raw_key = APIKeyModel.generate(self.user)
        from pipes.accounts.auth import APIKeyAuthentication
        self.auth = APIKeyAuthentication()

    def _request_with_header(self, header_value=None):
        request = self.factory.get('/')
        if header_value:
            request.META['HTTP_AUTHORIZATION'] = header_value
        return request

    def test_valid_key_returns_user_and_api_key(self):
        request = self._request_with_header(f'Token {self.raw_key}')
        user, auth_obj = self.auth.authenticate(request)
        self.assertEqual(user, self.user)
        self.assertEqual(auth_obj.pk, self.api_key.pk)

    def test_invalid_key_raises_authentication_failed(self):
        request = self._request_with_header('Token psk-invalid000000000000000000000000000000000')
        with self.assertRaises(AuthenticationFailed):
            self.auth.authenticate(request)

    def test_missing_header_returns_none(self):
        request = self._request_with_header()
        result = self.auth.authenticate(request)
        self.assertIsNone(result)

    def test_bearer_keyword_is_also_accepted(self):
        request = self._request_with_header(f'Bearer {self.raw_key}')
        result = self.auth.authenticate(request)
        self.assertIsNotNone(result)
        self.assertEqual(result[0], self.user)

    def test_unknown_keyword_returns_none(self):
        request = self._request_with_header(f'Basic {self.raw_key}')
        result = self.auth.authenticate(request)
        self.assertIsNone(result)

    def test_malformed_header_returns_none(self):
        request = self._request_with_header('Token')
        result = self.auth.authenticate(request)
        self.assertIsNone(result)

    def test_valid_key_updates_last_used_at(self):
        self.assertIsNone(self.api_key.last_used_at)
        request = self._request_with_header(f'Token {self.raw_key}')
        self.auth.authenticate(request)
        self.api_key.refresh_from_db()
        self.assertIsNotNone(self.api_key.last_used_at)


class ApiKeyViewTest(TestCase):
    def setUp(self):
        self.user = make_user('carol')
        self.client.force_login(self.user)
        self.url = reverse('account_apikey')

    def test_get_empty_state(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['api_key'])
        self.assertContains(response, 'Generate API Key')

    def test_get_with_existing_key(self):
        APIKeyModel.generate(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context['api_key'])
        self.assertContains(response, 'psk-')

    def test_post_generate_creates_key_and_shows_raw_key(self):
        response = self.client.post(self.url, {'action': 'generate'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(APIKeyModel.objects.filter(user=self.user).exists())
        raw_key = response.context['raw_key']
        self.assertTrue(raw_key.startswith('psk-'))

    def test_post_generate_twice_replaces_key(self):
        self.client.post(self.url, {'action': 'generate'})
        self.client.post(self.url, {'action': 'generate'})
        self.assertEqual(APIKeyModel.objects.filter(user=self.user).count(), 1)

    def test_post_revoke_deletes_key(self):
        APIKeyModel.generate(self.user)
        response = self.client.post(self.url, {'action': 'revoke'})
        self.assertRedirects(response, self.url)
        self.assertFalse(APIKeyModel.objects.filter(user=self.user).exists())

    def test_unauthenticated_redirects_to_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])


class APIKeyIntegrationTest(TestCase):
    def setUp(self):
        self.user = make_user('dave')
        self.api_key, self.raw_key = APIKeyModel.generate(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.project = Entity.objects.create(family='default', kind='project', name='proj')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=role
        )

    def test_pipeline_load_api_accepts_api_key(self):
        url = reverse('api_pipeline_load', args=[self.project.pk])
        response = self.client.get(url, HTTP_AUTHORIZATION=f'Token {self.raw_key}')
        self.assertNotEqual(response.status_code, 403)

    def test_pipeline_load_api_rejects_invalid_key(self):
        url = reverse('api_pipeline_load', args=[self.project.pk])
        response = self.client.get(url, HTTP_AUTHORIZATION='Token psk-invalid000000000000000000000000000000000')
        self.assertEqual(response.status_code, 401)
