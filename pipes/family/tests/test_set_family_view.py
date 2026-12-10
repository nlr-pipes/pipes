from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.family.models import Family


class SetFamilyViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default', 'version': '1.0.0'})
        Family.objects.get_or_create(name='gsc', defaults={'display_name': 'GSC', 'version': '0.1.0'})
        self.url = reverse('set_family')

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.post(self.url, {'family': 'gsc'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_sets_valid_family_in_session(self):
        self.client.login(username='u1', password='pass')
        self.client.post(self.url, {'family': 'gsc'}, HTTP_REFERER='/project-space/')
        self.assertEqual(self.client.session['active_family'], 'gsc')

    def test_redirects_to_referer(self):
        self.client.login(username='u1', password='pass')
        response = self.client.post(self.url, {'family': 'gsc'}, HTTP_REFERER='/project-space/projects/')
        self.assertRedirects(response, '/project-space/projects/', fetch_redirect_response=False)

    def test_redirects_to_root_when_no_referer(self):
        self.client.login(username='u1', password='pass')
        response = self.client.post(self.url, {'family': 'gsc'})
        self.assertRedirects(response, '/', fetch_redirect_response=False)

    def test_ignores_invalid_family_name(self):
        self.client.login(username='u1', password='pass')
        self.client.post(self.url, {'family': 'nonexistent'}, HTTP_REFERER='/project-space/')
        self.assertNotIn('active_family', self.client.session)

    def test_get_not_allowed(self):
        self.client.login(username='u1', password='pass')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_ignores_external_referer(self):
        self.client.login(username='u1', password='pass')
        response = self.client.post(self.url, {'family': 'gsc'}, HTTP_REFERER='https://evil.com/steal')
        self.assertRedirects(response, '/', fetch_redirect_response=False)
