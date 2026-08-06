import hashlib

from django.contrib.auth.models import User
from django.test import TestCase

from pipes.accounts.models import APIKey


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


class APIKeyModelTest(TestCase):
    def setUp(self):
        self.user = make_user('alice')

    def test_generate_returns_model_and_raw_key(self):
        api_key, raw_key = APIKey.generate(self.user)
        self.assertIsNotNone(api_key.pk)
        self.assertTrue(raw_key.startswith('psk-'))
        self.assertEqual(len(raw_key), 44)  # 'psk-' (4) + token_urlsafe(30) (~40 chars)

    def test_generate_stores_hash_not_raw_key(self):
        api_key, raw_key = APIKey.generate(self.user)
        expected_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        self.assertEqual(api_key.key_hash, expected_hash)
        self.assertNotEqual(api_key.key_hash, raw_key)

    def test_generate_stores_prefix(self):
        api_key, raw_key = APIKey.generate(self.user)
        self.assertEqual(api_key.prefix, raw_key[:12])

    def test_generate_revokes_existing_key(self):
        api_key1, _ = APIKey.generate(self.user)
        api_key2, _ = APIKey.generate(self.user)
        self.assertFalse(APIKey.objects.filter(pk=api_key1.pk).exists())
        self.assertEqual(APIKey.objects.filter(user=self.user).count(), 1)

    def test_one_key_per_user(self):
        APIKey.generate(self.user)
        APIKey.generate(self.user)
        self.assertEqual(APIKey.objects.count(), 1)

    def test_cascade_delete_with_user(self):
        APIKey.generate(self.user)
        self.user.delete()
        self.assertEqual(APIKey.objects.count(), 0)

    def test_last_used_at_initially_null(self):
        api_key, _ = APIKey.generate(self.user)
        self.assertIsNone(api_key.last_used_at)
