from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory

from pipes.family.context_processors import active_family_context
from pipes.family.models import Family


class ActiveFamilyContextProcessorTest(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='u1', password='pass')
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default', 'version': '1.0.0'})
        Family.objects.get_or_create(name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0'})

    def _make_request(self, session_family=None):
        request = self.factory.get('/')
        request.user = self.user
        request.session = {}
        if session_family:
            request.session['active_family'] = session_family
        return request

    def test_returns_default_family_when_session_unset(self):
        request = self._make_request()
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'default')

    def test_returns_selected_family_from_session(self):
        request = self._make_request(session_family='ifac')
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'ifac')

    def test_falls_back_to_default_on_stale_session_value(self):
        request = self._make_request(session_family='nonexistent')
        ctx = active_family_context(request)
        self.assertEqual(ctx['active_family'].name, 'default')

    def test_all_families_returned(self):
        request = self._make_request()
        ctx = active_family_context(request)
        names = list(ctx['all_families'].values_list('name', flat=True))
        self.assertIn('default', names)
        self.assertIn('ifac', names)

    def test_returns_empty_for_unauthenticated(self):
        from django.contrib.auth.models import AnonymousUser
        request = self._make_request()
        request.user = AnonymousUser()
        ctx = active_family_context(request)
        self.assertEqual(ctx, {})
