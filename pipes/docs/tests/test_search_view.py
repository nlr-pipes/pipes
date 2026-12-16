import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from wagtail.models import PageViewRestriction, Site

from pipes.docs.models import FullDoc, SideDoc


def make_doc(title, slug, text, restricted=False):
    root = Site.objects.get(is_default_site=True).root_page
    blocks = [{'type': 'richtext', 'value': f'<p>{text}</p>'}]
    page = root.add_child(instance=FullDoc(title=title, slug=slug, content=json.dumps(blocks)))
    if restricted:
        PageViewRestriction.objects.create(page=page, restriction_type=PageViewRestriction.LOGIN)
    return page


class DocsSearchViewTest(TestCase):

    def setUp(self):
        cache.clear()  # Wagtail caches the site root paths, which other docs tests change
        self.url = reverse('docs:search')
        make_doc('Inviting people', 'inviting', 'Press Invite and enter an email address.')
        make_doc('Catalog basics', 'catalog', 'A catalog groups tools. Invite curators too.')
        make_doc('Secret page', 'secret', 'Invite secret handshake.', restricted=True)

    def test_anonymous_can_search(self):
        resp = self.client.get(self.url, {'q': 'invite'})
        self.assertEqual(resp.status_code, 200)
        titles = [r['page'].title for r in resp.context['results']]
        self.assertEqual(sorted(titles), ['Catalog basics', 'Inviting people'])
        self.assertContains(resp, 'Inviting people')

    def test_restricted_page_is_not_listed(self):
        resp = self.client.get(self.url, {'q': 'handshake'})
        self.assertEqual(resp.context['results'], [])
        self.assertContains(resp, 'No pages found')

    def test_empty_query_shows_hint(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['results'], [])
        self.assertContains(resp, 'Type a word or phrase')

    def test_logged_in_user_gets_page(self):
        User.objects.create_user('u', password='pass')
        self.client.login(username='u', password='pass')
        resp = self.client.get(self.url, {'q': 'catalog'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r['page'].title for r in resp.context['results']], ['Catalog basics'])

    def test_search_form_is_on_docs_pages(self):
        page = FullDoc.objects.get(slug='inviting')
        host = Site.objects.get(is_default_site=True).hostname
        action = f'action="{reverse("docs:search")}"'
        # anonymous: in the sidebar; logged in: in the sub navigation bar
        self.assertContains(self.client.get(page.url, HTTP_HOST=host), action)
        User.objects.create_user('u2', password='pass')
        self.client.login(username='u2', password='pass')
        self.assertContains(self.client.get(page.url, HTTP_HOST=host), action)


class SideDocPageLayoutTest(TestCase):
    """A SideDoc opened from a search result uses the same layout as the other docs pages."""

    def setUp(self):
        cache.clear()
        root = Site.objects.get(is_default_site=True).root_page
        self.page = root.add_child(instance=SideDoc(title='Help diagrams', slug='help-diagrams', content='[]'))
        self.host = Site.objects.get(is_default_site=True).hostname

    def test_anonymous_gets_narrow_layout_without_left_column(self):
        resp = self.client.get(self.page.url, HTTP_HOST=self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<div class="container py-4">')
        self.assertNotContains(resp, 'id="left-sidebar"')
        self.assertContains(resp, 'docs-inline-sidebar')


class RemoveLinkConfirmTest(TestCase):
    """Removing a sidebar link asks a superuser to confirm in a modal first."""

    def setUp(self):
        from pipes.docs.models import DocsMenu, DocsMenuItem
        cache.clear()
        self.page = make_doc('Guide', 'guide', 'Some text.')
        menu = DocsMenu.objects.create(name='Main')
        DocsMenuItem.objects.create(name='Guide link', link=self.page, page=menu)
        self.host = Site.objects.get(is_default_site=True).hostname

    def test_superuser_remove_button_opens_the_modal(self):
        User.objects.create_superuser('root', 'r@b.com', 'pass')
        self.client.login(username='root', password='pass')
        resp = self.client.get(self.page.url, HTTP_HOST=self.host)
        self.assertContains(resp, 'id="removeDocLinkModal"')
        self.assertContains(resp, 'data-bs-target="#removeDocLinkModal"')
        self.assertNotContains(resp, 'hx-delete')

    def test_regular_user_has_no_remove_controls(self):
        User.objects.create_user('plain', password='pass')
        self.client.login(username='plain', password='pass')
        resp = self.client.get(self.page.url, HTTP_HOST=self.host)
        self.assertNotContains(resp, 'removeDocLinkModal')
