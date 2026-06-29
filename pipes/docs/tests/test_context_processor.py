from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from unittest.mock import patch, MagicMock

from pipes.docs.context_processors import side_doc_context


class SideDocContextProcessorTest(TestCase):

    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='tester', password='pass')
        self.superuser = User.objects.create_superuser(username='admin', password='pass', email='a@b.com')

    def _make_request(self, view_name, user=None):
        request = self.factory.get('/')
        request.user = user or self.user
        match = MagicMock()
        match.view_name = view_name
        request.resolver_match = match
        return request

    def test_returns_minimal_dict_when_no_resolver_match(self):
        request = self.factory.get('/')
        request.user = self.user
        request.resolver_match = None
        result = side_doc_context(request)
        self.assertEqual(result, {'side_doc_pages': []})

    def test_returns_none_side_doc_when_no_binding(self):
        request = self._make_request('project_overview')
        result = side_doc_context(request)
        self.assertIsNone(result['side_doc_page'])
        self.assertEqual(result['side_doc_view_name'], 'project_overview')
        self.assertFalse(result['side_doc_binding_orphaned'])

    def test_right_sidebar_hidden_for_regular_user_with_no_content(self):
        request = self._make_request('project_overview', user=self.user)
        result = side_doc_context(request)
        self.assertTrue(result['right_sidebar_hidden'])

    def test_right_sidebar_not_hidden_for_superuser_with_no_content(self):
        request = self._make_request('project_overview', user=self.superuser)
        result = side_doc_context(request)
        self.assertFalse(result.get('right_sidebar_hidden', False))
