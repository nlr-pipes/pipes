import re

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class CatalogItemCurateViewPublicApprovalTest(TestCase):
    """`approved_public` is a boolean flag on CatalogCurationItem, independent
    of `status`. Setting it True requires, in the same POST: status='curated'
    AND both terms-agreement checkboxes checked. Any other combination saves
    approved_public=False — which is what auto-clears a previously-approved
    item the instant its status moves away from 'curated'."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.admin_user = User.objects.create_user(username='admin_pub', password='pass')
        self.curator_user = User.objects.create_user(username='curator_pub', password='pass')
        self.catalog = Catalog.objects.create(name='Cat Pub', created_by=self.admin_user)

        admin_role = AccessRole.objects.get(name='Admin')
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.get_or_create(
            user=self.admin_user, content_type=ct_catalog, object_id=self.catalog.pk,
            defaults={'role': admin_role},
        )

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Cat Pub Reviewers')
        GroupResourceBinding.objects.create(group=group, content_type=ct_catalog, object_id=self.catalog.pk)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        e = Entity.objects.create(family='default', kind='catalog_model', name='pub_model', created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'pub_model', 'catalog_schema': 'default_catalog_model', 'type': 'Capacity Expansion',
                      'description': 'desc', 'requirements': {}, 'other': {}},
        )
        self.item = CatalogItem.objects.create(entity=e, entity_version=self.ev, created_by=self.admin_user)
        self.catalog.items.add(self.item)

        self.url = reverse('catalog_item_curate', args=[self.catalog.pk, self.item.pk])

    def _base_post(self, **overrides):
        post = {
            'name': 'pub_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'desc',
            'note': '',
        }
        post.update(overrides)
        return post

    def test_approve_public_with_curated_status_and_both_checkboxes_succeeds(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'curated')
        self.assertTrue(curation_item.approved_public)
        self.assertTrue(curation_item.database_terms_agreed)
        self.assertEqual(curation_item.database_terms_agreed_by, self.curator_user)
        self.assertTrue(curation_item.assistant_terms_agreed)
        self.assertEqual(curation_item.assistant_terms_agreed_by, self.curator_user)

    def test_approve_public_missing_database_terms_checkbox_rejects_whole_save(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'assistant_terms_agreed': '1',
        }))
        self.assertEqual(response.status_code, 200)
        self.assertIn('must agree', response.content.decode().lower())

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, CatalogCurationItem.Status.UNCURATED)
        self.assertFalse(curation_item.approved_public)
        self.assertFalse(curation_item.database_terms_agreed)

    def test_approve_public_missing_assistant_terms_checkbox_rejects_whole_save(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
        }))
        self.assertEqual(response.status_code, 200)

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, CatalogCurationItem.Status.UNCURATED)
        self.assertFalse(curation_item.approved_public)
        self.assertFalse(curation_item.assistant_terms_agreed)

    def test_approve_public_requested_with_non_curated_status_is_auto_cleared_not_rejected(self):
        """Requesting approved_public while picking a non-'curated' status
        never blocks the save — it just saves approved_public=False."""
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(**{
            'status': 'in_curation',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))
        self.assertEqual(response.status_code, 302)

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'in_curation')
        self.assertFalse(curation_item.approved_public)

    def test_normal_status_change_without_approved_public_checkbox_does_not_require_terms(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(status='curated'))

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'curated')
        self.assertFalse(curation_item.approved_public)
        self.assertFalse(curation_item.database_terms_agreed)
        self.assertFalse(curation_item.assistant_terms_agreed)

    def test_status_choices_are_the_three_ordinary_statuses(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        status_values = {value for value, _ in response.context['status_choices']}
        self.assertEqual(status_values, {
            CatalogCurationItem.Status.UNCURATED,
            CatalogCurationItem.Status.IN_CURATION,
            CatalogCurationItem.Status.CURATED,
        })

    def test_reverting_status_away_from_curated_auto_clears_approved_public(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertTrue(curation_item.approved_public)

        # Revert status; even if the (now-stale) approved_public checkbox is
        # still submitted as checked, it must be auto-cleared, not rejected.
        response = self.client.post(self.url, self._base_post(**{
            'status': 'in_curation',
            'approved_public': '1',
        }))
        self.assertEqual(response.status_code, 302)
        curation_item.refresh_from_db()
        self.assertEqual(curation_item.status, 'in_curation')
        self.assertFalse(curation_item.approved_public)

    def test_reapproving_after_revert_requires_fresh_terms_agreement(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))
        self.client.post(self.url, self._base_post(status='in_curation'))
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'in_curation')
        self.assertFalse(curation_item.approved_public)

        # Re-approve without re-checking the boxes -> rejected.
        response = self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
        }))
        self.assertEqual(response.status_code, 200)
        curation_item.refresh_from_db()
        self.assertFalse(curation_item.approved_public)

        # Re-approve properly -> succeeds again.
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))
        curation_item.refresh_from_db()
        self.assertTrue(curation_item.approved_public)

    def test_approve_public_page_shows_terms_links(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn(reverse('database_terms'), html)
        self.assertIn(reverse('assistant_terms'), html)

    def test_approved_item_shows_terms_checkboxes_as_checked_on_reload(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }))

        response = self.client.get(self.url)
        html = response.content.decode()
        db_checkbox = re.search(r'<input[^>]*id="id_database_terms_agreed"[^>]*>', html).group()
        assistant_checkbox = re.search(r'<input[^>]*id="id_assistant_terms_agreed"[^>]*>', html).group()
        self.assertIn('checked', db_checkbox)
        self.assertIn('checked', assistant_checkbox)

    def test_unapproved_item_shows_terms_checkboxes_as_unchecked(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        db_checkbox = re.search(r'<input[^>]*id="id_database_terms_agreed"[^>]*>', html).group()
        assistant_checkbox = re.search(r'<input[^>]*id="id_assistant_terms_agreed"[^>]*>', html).group()
        self.assertNotIn('checked', db_checkbox)
        self.assertNotIn('checked', assistant_checkbox)

    def test_normal_save_redirects_back_to_same_curate_page_with_success_message(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(status='curated'), follow=True)
        self.assertRedirects(response, self.url)
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('saved' in m.lower() for m in messages))

    def test_approve_public_redirects_to_curation_page_with_success_message(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'database_terms_agreed': '1',
            'assistant_terms_agreed': '1',
        }), follow=True)
        self.assertRedirects(response, reverse('catalog_curation', kwargs={'pk': self.catalog.pk}))
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('approved for public' in m.lower() for m in messages))
