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
    """`approved_public` is a boolean flag on CatalogItem (global to the
    item, not per-catalog), independent of CatalogCurationItem.status.
    Setting it True requires, in the same POST, status='curated' in the
    catalog being curated — reverting status away from 'curated' in that
    same catalog auto-clears it."""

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
                      'description': 'desc', 'requirements': {}, 'other': {},
                      'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                                   'organization': 'NLR'}]},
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

    def test_approve_public_with_curated_status_succeeds(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'agree_publication_disclaimer': '1',
        }))

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.item.refresh_from_db()
        self.assertEqual(curation_item.status, 'curated')
        self.assertTrue(self.item.approved_public)
        self.assertEqual(self.item.published_by, self.curator_user)
        self.assertIsNotNone(self.item.published_at)

    def test_approve_public_requested_with_non_curated_status_is_auto_cleared_not_rejected(self):
        """Requesting approved_public while picking a non-'curated' status
        never blocks the save — it just leaves approved_public=False."""
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url, self._base_post(**{
            'status': 'in_curation',
            'approved_public': '1',
            'agree_publication_disclaimer': '1',
        }))
        self.assertEqual(response.status_code, 302)

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.item.refresh_from_db()
        self.assertEqual(curation_item.status, 'in_curation')
        self.assertFalse(self.item.approved_public)

    def test_normal_status_change_without_approved_public_checkbox_leaves_it_unapproved(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(status='curated'))

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.item.refresh_from_db()
        self.assertEqual(curation_item.status, 'curated')
        self.assertFalse(self.item.approved_public)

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
            'agree_publication_disclaimer': '1',
        }))
        self.item.refresh_from_db()
        self.assertTrue(self.item.approved_public)

        # Revert status; even if the (now-stale) approved_public checkbox is
        # still submitted as checked, it must be auto-cleared, not rejected.
        response = self.client.post(self.url, self._base_post(**{
            'status': 'in_curation',
            'approved_public': '1',
            'agree_publication_disclaimer': '1',
        }))
        self.assertEqual(response.status_code, 302)
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.item.refresh_from_db()
        self.assertEqual(curation_item.status, 'in_curation')
        self.assertFalse(self.item.approved_public)
        self.assertIsNone(self.item.published_by)
        self.assertIsNone(self.item.published_at)

    def test_reapproving_after_revert_succeeds(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'agree_publication_disclaimer': '1',
        }))
        self.client.post(self.url, self._base_post(status='in_curation'))
        self.item.refresh_from_db()
        self.assertFalse(self.item.approved_public)

        self.client.post(self.url, self._base_post(**{
            'status': 'curated',
            'approved_public': '1',
            'agree_publication_disclaimer': '1',
        }))
        self.item.refresh_from_db()
        self.assertTrue(self.item.approved_public)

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
            'agree_publication_disclaimer': '1',
        }), follow=True)
        self.assertRedirects(response, reverse('catalog_detail', kwargs={'pk': self.catalog.pk}))
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('approved for public' in m.lower() for m in messages))
