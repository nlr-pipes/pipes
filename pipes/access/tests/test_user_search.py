import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class UserSearchViewTest(TestCase):

    def setUp(self):
        self.searcher = User.objects.create_superuser(username='searcher', email='searcher@example.com', password='pass')
        User.objects.create_user(username='alice', email='alice@example.com', password='pass')
        User.objects.create_user(username='alicia', email='alicia@example.com', password='pass')
        User.objects.create_user(username='bob', email='bob@example.com', password='pass')

    def _url(self, q=''):
        return reverse('access_user_search') + f'?q={q}'

    def test_unauthenticated_returns_302(self):
        response = self.client.get(self._url('alice'))
        self.assertEqual(response.status_code, 302)

    def test_returns_matching_users_by_username_prefix(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('alic'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        usernames = [u['username'] for u in data]
        self.assertIn('alice', usernames)
        self.assertIn('alicia', usernames)
        self.assertNotIn('bob', usernames)

    def test_returns_matching_users_by_email_prefix(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('bob@'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        usernames = [u['username'] for u in data]
        self.assertIn('bob', usernames)

    def test_empty_query_returns_empty_list(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url(''))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data, [])

    def test_response_contains_id_username_email_fields(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('alice'))
        data = json.loads(response.content)
        self.assertTrue(len(data) > 0)
        self.assertIn('id', data[0])
        self.assertIn('username', data[0])
        self.assertIn('email', data[0])

    def test_returns_at_most_20_results(self):
        self.client.force_login(self.searcher)
        for i in range(25):
            User.objects.create_user(username=f'testuser{i}', password='pass')
        response = self.client.get(self._url('testuser'))
        data = json.loads(response.content)
        self.assertEqual(len(data), 20)

    def test_inactive_user_is_excluded(self):
        User.objects.create_user(username='pending', email='pending@example.com',
                                 password='pass', is_active=False)
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('pending'))
        data = json.loads(response.content)
        self.assertEqual(data, [])

    def test_non_superuser_is_refused(self):
        regular = User.objects.create_user(username='regular', email='regular@example.com', password='pass')
        self.client.force_login(regular)
        self.assertEqual(self.client.get(self._url('alice')).status_code, 403)
