from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.helpers.public_approval_email import send_public_approval_email
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def bind_curator(resource, user):
    role = make_role('Curator', 4)
    group = AccessGroup.objects.create(name=f'curators-{type(resource).__name__}-{resource.pk}-{user.pk}')
    GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group, content_type=ContentType.objects.get_for_model(resource), object_id=resource.pk,
    )


def make_item(name='pub_item'):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'catalog_schema': 'default_catalog_model', 'type': 'Capacity Expansion',
                  'description': 'desc', 'requirements': {}, 'other': {},
                  'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                               'organization': 'NLR'}]},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev)


class SendPublicApprovalEmailRecipientsTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.catalog = Catalog.objects.create(name='Cat')
        self.item = make_item()
        self.catalog.items.add(self.item)
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='A')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='B')
        self.group_a.items.add(self.item)
        self.group_b.items.add(self.item)
        self.curator = User.objects.create_user(username='actor', email='actor@example.com', password='x')
        self.catalog_wide_curator = User.objects.create_user(username='wide', email='wide@example.com', password='x')
        self.group_a_curator = User.objects.create_user(username='ga', email='ga@example.com', password='x')
        self.group_b_curator = User.objects.create_user(username='gb', email='gb@example.com', password='x')
        bind_curator(self.catalog, self.catalog_wide_curator)
        bind_curator(self.group_a, self.group_a_curator)
        bind_curator(self.group_b, self.group_b_curator)
        bind_curator(self.catalog, self.curator)  # acting curator also a catalog-wide curator
        # Catalog.items.add() above already auto-seeds a CatalogCurationItem row
        # via the post_add m2m_changed signal (ADR 0020 §3) — update it in place
        # rather than creating a second row that would violate the unique
        # constraint on (catalog, item).
        self.curation_item, _ = CatalogCurationItem.objects.update_or_create(
            catalog=self.catalog, item=self.item,
            defaults={'status': CatalogCurationItem.Status.CURATED},
        )
        self.item.approved_public = True
        self.item.save(update_fields=['approved_public'])

    def _request(self):
        req = RequestFactory().get('/')
        req.user = self.curator
        return req

    def test_cc_includes_both_matching_groups_curators(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        sent = mail.outbox[0]
        self.assertIn('ga@example.com', sent.cc)
        self.assertIn('gb@example.com', sent.cc)
        self.assertIn('wide@example.com', sent.cc)

    def test_acting_curator_not_duplicated_into_cc(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['actor@example.com'])
        self.assertNotIn('actor@example.com', sent.cc)

    def test_bcc_is_team_email(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        self.assertEqual(mail.outbox[0].bcc, [settings.PIPES_TEAM_EMAIL])

    def test_body_contains_item_name_metadata_and_links(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        body = mail.outbox[0].body
        self.assertIn('pub_item', body)
        self.assertIn('Capacity Expansion', body)
        self.assertIn('/browse/', body)
        self.assertIn(f'/catalog/models/{self.item.pk}/', body)


class SendPublicApprovalEmailEdgeCasesTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.catalog = Catalog.objects.create(name='Cat2')
        self.item = make_item('i2')
        self.catalog.items.add(self.item)
        self.curation_item, _ = CatalogCurationItem.objects.update_or_create(
            catalog=self.catalog, item=self.item,
            defaults={'status': CatalogCurationItem.Status.CURATED},
        )
        self.item.approved_public = True
        self.item.save(update_fields=['approved_public'])

    def _request(self, user):
        req = RequestFactory().get('/')
        req.user = user
        return req

    def test_blank_acting_user_email_skips_send(self):
        user = User.objects.create_user(username='noemail', email='', password='x')
        result = send_public_approval_email(self._request(user), self.catalog, self.item, self.curation_item)
        self.assertFalse(result)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)

    def test_send_failure_returns_false_not_raises(self):
        from unittest.mock import patch
        user = User.objects.create_user(username='failer', email='failer@example.com', password='x')
        with patch('pipes.catalog.helpers.public_approval_email.EmailMessage.send', side_effect=Exception('smtp down')):
            result = send_public_approval_email(self._request(user), self.catalog, self.item, self.curation_item)
        self.assertFalse(result)


class CatalogItemCurateViewSendsApprovalEmailTest(TestCase):
    """Integration tests wiring send_public_approval_email into the
    CatalogItemCurateView POST handler — email fires exactly once on a
    successful public approval, never on a plain Save or a rejected
    approval attempt."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.admin_user = User.objects.create_user(username='admin_wire', password='pass')
        self.curator_user = User.objects.create_user(
            username='curator_wire', email='curator_wire@example.com', password='pass',
        )
        self.catalog = Catalog.objects.create(name='Cat Wire', created_by=self.admin_user)

        admin_role = AccessRole.objects.get(name='Admin')
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.get_or_create(
            user=self.admin_user, content_type=ct_catalog, object_id=self.catalog.pk,
            defaults={'role': admin_role},
        )

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Cat Wire Reviewers')
        GroupResourceBinding.objects.create(group=group, content_type=ct_catalog, object_id=self.catalog.pk)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        e = Entity.objects.create(family='default', kind='catalog_model', name='wire_model', created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'wire_model', 'catalog_schema': 'default_catalog_model', 'type': 'Capacity Expansion',
                      'description': 'desc', 'requirements': {}, 'other': {},
                      'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                                   'organization': 'NLR'}]},
        )
        self.item = CatalogItem.objects.create(entity=e, entity_version=self.ev, created_by=self.admin_user)
        self.catalog.items.add(self.item)

        self.url = reverse('catalog_item_curate', args=[self.catalog.pk, self.item.pk])

    def _base_post(self, **overrides):
        post = {
            'name': 'wire_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'desc',
            'note': '',
        }
        post.update(overrides)
        return post

    def test_successful_public_approval_sends_one_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated', 'approved_public': '1', 'agree_publication_disclaimer': '1',
        }))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].content_subtype, 'html')
        self.assertEqual(mail.outbox[0].to, ['curator_wire@example.com'])
        self.assertEqual(mail.outbox[0].bcc, [settings.PIPES_TEAM_EMAIL])

    def test_send_failure_does_not_block_redirect(self):
        from unittest.mock import patch
        self.client.force_login(self.curator_user)
        with patch('pipes.catalog.helpers.public_approval_email.EmailMessage.send', side_effect=Exception('smtp down')):
            response = self.client.post(self.url, self._base_post(**{
                'status': 'curated', 'approved_public': '1', 'agree_publication_disclaimer': '1',
            }))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('catalog_detail', kwargs={'pk': self.catalog.pk}))

    def test_plain_save_sends_no_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(status='curated'))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)

    def test_non_curated_status_with_approval_requested_sends_no_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'in_curation', 'approved_public': '1', 'agree_publication_disclaimer': '1',
        }))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)
