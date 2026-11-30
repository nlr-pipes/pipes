from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Page

from pipes.docs.models import DocsMenu, DocsMenuItem, FullDoc, SideDoc, ViewSideDocBinding


def create_side_doc(title="Test SideDoc"):
    root = Page.objects.filter(depth=1).first()
    if root is None:
        root = Page.add_root(title="Root", slug="root")
    page = root.add_child(instance=SideDoc(
        title=title,
        slug=title.lower().replace(' ', '-'),
        content='[]',
    ))
    page.save_revision().publish()
    return SideDoc.objects.get(pk=page.pk)


class RightSidebarBindingViewTest(TestCase):

    def setUp(self):
        self.superuser = User.objects.create_superuser('admin', 'a@b.com', 'pass')
        self.user = User.objects.create_user('regular', password='pass')
        self.side_doc = create_side_doc()

    def test_upsert_binding_requires_superuser(self):
        self.client.login(username='regular', password='pass')
        resp = self.client.post(reverse('docs:right_binding_upsert'), {
            'view_name': 'project_overview',
            'page_id': self.side_doc.pk,
        })
        self.assertEqual(resp.status_code, 403)

    def test_upsert_binding_creates_binding(self):
        self.client.login(username='admin', password='pass')
        resp = self.client.post(reverse('docs:right_binding_upsert'), {
            'view_name': 'project_overview',
            'page_id': self.side_doc.pk,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(ViewSideDocBinding.objects.filter(view_name='project_overview').exists())

    def test_delete_binding_requires_superuser(self):
        ViewSideDocBinding.objects.create(view_name='project_overview', page=self.side_doc)
        self.client.login(username='regular', password='pass')
        resp = self.client.delete(reverse('docs:right_binding_delete', args=['project_overview']))
        self.assertEqual(resp.status_code, 403)

    def test_delete_binding_removes_binding(self):
        ViewSideDocBinding.objects.create(view_name='project_overview', page=self.side_doc)
        self.client.login(username='admin', password='pass')
        resp = self.client.delete(reverse('docs:right_binding_delete', args=['project_overview']))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(ViewSideDocBinding.objects.filter(view_name='project_overview').exists())

    def test_right_pages_lists_side_docs(self):
        self.client.login(username='admin', password='pass')
        resp = self.client.get(reverse('docs:right_pages'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Test SideDoc')


def create_full_doc(title="Full Doc 1"):
    root = Page.objects.filter(depth=1).first()
    if root is None:
        root = Page.add_root(title="Root", slug="root")
    page = root.add_child(instance=FullDoc(
        title=title,
        slug=title.lower().replace(' ', '-'),
        content='[]',
    ))
    page.save_revision().publish()
    return FullDoc.objects.get(pk=page.pk)


def get_or_create_menu():
    menu, _ = DocsMenu.objects.get_or_create(name='Main', defaults={'slug': 'main'})
    return menu


class LeftSidebarViewTest(TestCase):

    def setUp(self):
        self.superuser = User.objects.create_superuser('admin2', 'b@b.com', 'pass')
        self.user = User.objects.create_user('regular2', password='pass')
        self.full_doc = create_full_doc()
        self.menu = get_or_create_menu()

    def test_left_pages_requires_superuser(self):
        self.client.login(username='regular2', password='pass')
        resp = self.client.get(reverse('docs:left_pages'))
        self.assertEqual(resp.status_code, 403)

    def test_left_pages_returns_full_docs(self):
        self.client.login(username='admin2', password='pass')
        resp = self.client.get(reverse('docs:left_pages'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Full Doc 1')

    def test_create_item_requires_superuser(self):
        self.client.login(username='regular2', password='pass')
        resp = self.client.post(reverse('docs:left_item_create'), {
            'name': 'My Link',
            'page_id': self.full_doc.pk,
        })
        self.assertEqual(resp.status_code, 403)

    def test_create_item_adds_menu_item(self):
        self.client.login(username='admin2', password='pass')
        resp = self.client.post(reverse('docs:left_item_create'), {
            'name': 'My Link',
            'page_id': self.full_doc.pk,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(DocsMenuItem.objects.filter(name='My Link').exists())

    def test_delete_item_requires_superuser(self):
        item = DocsMenuItem.objects.create(name='X', link=self.full_doc, page=self.menu)
        self.client.login(username='regular2', password='pass')
        resp = self.client.delete(reverse('docs:left_item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_delete_item_removes_menu_item(self):
        item = DocsMenuItem.objects.create(name='X', link=self.full_doc, page=self.menu)
        self.client.login(username='admin2', password='pass')
        resp = self.client.delete(reverse('docs:left_item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(DocsMenuItem.objects.filter(pk=item.pk).exists())


class LeftSidebarCsrfTokenTest(TestCase):
    """left-sidebar.js sends the reorder PATCH with the token from `data-csrf-token`.

    Production sets CSRF_COOKIE_HTTPONLY, so the script cannot read the token from
    document.cookie; the sidebar list must carry it itself.
    """

    def test_sidebar_list_carries_csrf_token(self):
        import re

        from django.template.loader import render_to_string
        from django.test import RequestFactory

        request = RequestFactory().get('/docs/')
        request.session = {}
        request.user = User.objects.create_superuser('admin', 'a@b.com', 'pass')
        html = render_to_string('docs-left-sidebar.html', {'menuitems': []}, request=request)
        match = re.search(r'id="left-sidebar-items"[^>]*data-csrf-token="([^"]+)"', html)
        self.assertIsNotNone(match)
        self.assertNotEqual(match.group(1), 'NOTPROVIDED')
