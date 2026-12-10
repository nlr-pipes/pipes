from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.family.models import Family


class SectionFamilyDefaultTests(TestCase):
    """My Catalog opens on GSC, My Project on Default; the switcher still works there."""

    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default', 'version': '1.0.0'})
        Family.objects.get_or_create(name='gsc', defaults={'display_name': 'GSC', 'version': '0.1.0'})
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.login(username='u1', password='pass')

    def family(self):
        return self.client.session.get('active_family')

    def test_mycatalog_opens_on_gsc(self):
        self.client.get(reverse('project_space'))
        self.assertEqual(self.family(), 'default')
        r = self.client.get(reverse('catalog_space'))
        self.assertEqual(self.family(), 'gsc')
        self.assertEqual(r.context['active_family'].name, 'gsc')

    def test_myproject_opens_on_default(self):
        self.client.get(reverse('catalog_space'))
        self.client.get(reverse('project_space'))
        self.assertEqual(self.family(), 'default')

    def test_switch_on_landing_page_is_kept_for_that_redirect(self):
        r = self.client.post(reverse('set_family'), {'family': 'default'},
                             HTTP_REFERER='/catalog-space/', follow=True)
        self.assertEqual(r.context['active_family'].name, 'default')
        # Opening the page again applies its default once more.
        self.client.get(reverse('catalog_space'))
        self.assertEqual(self.family(), 'gsc')

    def test_switch_elsewhere_does_not_block_the_landing_default(self):
        self.client.post(reverse('set_family'), {'family': 'default'},
                         HTTP_REFERER='/catalog/models/')
        self.client.get(reverse('catalog_space'))
        self.assertEqual(self.family(), 'gsc')

    def test_missing_family_leaves_session_alone(self):
        Family.objects.filter(name='gsc').delete()
        self.client.get(reverse('project_space'))
        self.client.get(reverse('catalog_space'))
        self.assertEqual(self.family(), 'default')
