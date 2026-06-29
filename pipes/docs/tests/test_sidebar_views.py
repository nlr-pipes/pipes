from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Page, Site

from pipes.docs.models import SideDoc, ViewSideDocBinding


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
