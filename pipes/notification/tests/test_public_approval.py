from django.conf import settings
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings

from pipes.notification.helpers.public_approval import send_public_approval_email
from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus


def request_for(user):
    req = RequestFactory().get('/')
    req.user = user
    return req


class SendPublicApprovalEmailRecipientsTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.group_a = make_group(self.catalog, 'A')
        self.group_b = make_group(self.catalog, 'B')
        self.item = make_catalog_item(
            self.catalog, make_master('pub_item'), status=S.PUBLISHED,
            group=self.group_a, approved_public=True)
        self.curator = make_user('actor')
        self.catalog_wide_curator = make_user('wide')
        self.group_a_curator = make_user('ga')
        self.group_b_curator = make_user('gb')
        bind(self.catalog_wide_curator, self.catalog, 'Curator')
        bind(self.group_a_curator, self.group_a, 'Curator')
        bind(self.group_b_curator, self.group_b, 'Curator')
        bind(self.curator, self.catalog, 'Curator')  # acting curator also a catalog-wide curator

    @override_settings(PIPES_TEAM_EMAIL='')
    def test_no_bcc_when_team_email_empty(self):
        self.assertTrue(send_public_approval_email(request_for(self.curator), self.item))
        self.assertEqual(mail.outbox[0].bcc, [])

    def test_cc_includes_catalog_wide_and_own_group_curators_only(self):
        send_public_approval_email(request_for(self.curator), self.item)
        sent = mail.outbox[0]
        self.assertIn('ga@example.com', sent.cc)
        self.assertIn('wide@example.com', sent.cc)
        self.assertNotIn('gb@example.com', sent.cc)

    def test_ungrouped_item_cc_has_only_catalog_wide_curators(self):
        self.item.group = None
        self.item.save()
        send_public_approval_email(request_for(self.curator), self.item)
        sent = mail.outbox[0]
        self.assertEqual(sent.cc, ['wide@example.com'])

    def test_acting_curator_not_duplicated_into_cc(self):
        send_public_approval_email(request_for(self.curator), self.item)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['actor@example.com'])
        self.assertNotIn('actor@example.com', sent.cc)

    def test_bcc_is_team_email(self):
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertEqual(mail.outbox[0].bcc, [settings.PIPES_TEAM_EMAIL])

    def test_body_contains_item_name_metadata_and_links(self):
        send_public_approval_email(request_for(self.curator), self.item)
        body = mail.outbox[0].body
        self.assertIn('pub_item', body)
        self.assertIn('Capacity Expansion', body)
        self.assertIn(f'/catalogs/{self.item.catalog_id}/', body)
        self.assertIn(f'/catalog/models/{self.item.pk}/', body)

    def test_body_uses_live_copy_not_pending(self):
        live = dict(self.item.live_metadata, other={'note': 'LIVE-TEXT'})
        self.item.live_metadata = live
        self.item.pending_metadata = dict(live, other={'note': 'PENDING-SECRET'})
        self.item.save()
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertIn('LIVE-TEXT', mail.outbox[0].body)
        self.assertNotIn('PENDING-SECRET', mail.outbox[0].body)


class SendPublicApprovalEmailEdgeCasesTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat2')
        self.item = make_catalog_item(
            self.catalog, make_master('i2'), status=S.PUBLISHED, approved_public=True)

    def test_blank_acting_user_email_skips_send(self):
        user = make_user('noemail')
        user.email = ''
        user.save()
        self.assertFalse(send_public_approval_email(request_for(user), self.item))
        self.assertEqual(len(mail.outbox), 0)

    def test_send_failure_returns_false_not_raises(self):
        from unittest.mock import patch
        user = make_user('failer')
        with patch('pipes.notification.helpers.public_approval.EmailMessage.send',
                   side_effect=Exception('smtp down')):
            self.assertFalse(send_public_approval_email(request_for(user), self.item))
