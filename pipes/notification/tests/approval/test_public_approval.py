from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.notification.helpers.approval.public_approval import build_public_approval_plan
from pipes.notification.helpers.plan import safe_build, send_plans
from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus


def request_for(user):
    req = RequestFactory().get('/')
    req.user = user
    return req


def send_public_approval_email(request, item, *, notify_contacts=False):
    """Build and send in false mode (everyone); True only when a message went out."""
    before = len(mail.outbox)
    plan = safe_build(build_public_approval_plan, request, item, notify_contacts=notify_contacts)
    send_plans([plan] if plan else [], set(), None)
    return len(mail.outbox) > before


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

    def test_to_holds_the_approver_and_catalog_wide_and_own_group_curators_only(self):
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['actor@example.com'])
        self.assertEqual(sorted(sent.cc), ['ga@example.com', 'wide@example.com'])
        self.assertNotIn('gb@example.com', sent.to + sent.cc)

    def test_ungrouped_item_to_has_only_catalog_wide_curators(self):
        self.item.group = None
        self.item.save()
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertEqual(mail.outbox[0].to, ['actor@example.com'])
        self.assertEqual(mail.outbox[0].cc, ['wide@example.com'])

    def test_acting_curator_listed_once(self):
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertEqual(mail.outbox[0].to.count('actor@example.com'), 1)

    def test_body_is_email_safe_and_uses_one_font_size(self):
        import re
        send_public_approval_email(request_for(self.curator), self.item)
        body = mail.outbox[0].body
        self.assertNotIn('class=', body)
        self.assertNotIn('rem;', body)
        # 10px is the automatic-email note
        self.assertLessEqual(set(re.findall(r'font-size:\s*(\d+)px', body)), {'10', '11', '12', '16'})
        self.assertNotRegex(body, r'<(td|p|li|div)(?![^>]*font-family)[^>]*font-size')

    def test_has_no_bcc(self):
        send_public_approval_email(request_for(self.curator), self.item)
        self.assertEqual(mail.outbox[0].bcc, [])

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
        with patch('pipes.notification.helpers.plan.EmailMessage.send',
                   side_effect=Exception('smtp down')):
            self.assertFalse(send_public_approval_email(request_for(user), self.item))


class PublicApprovalContactCopiesTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.actor = make_user('actor')
        bind(self.actor, self.catalog, 'Curator')
        self.cc_curator = make_user('wide')
        bind(self.cc_curator, self.catalog, 'Curator')
        meta = {'name': 'pub', 'authors': [{'email': 'a@example.org'}, {'email': 'b@example.org'}]}
        self.item = make_catalog_item(
            self.catalog, make_master('pub', metadata=meta), status=S.PUBLISHED, approved_public=True)

    def test_contacts_are_the_to_line_and_the_rest_are_cc_when_flag_set(self):
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sorted(sent.to), ['a@example.org', 'b@example.org'])
        self.assertEqual(sorted(sent.cc), ['actor@example.com', 'wide@example.com'])
        self.assertEqual((sent.bcc, sent.content_subtype), ([], 'html'))

    def test_without_contacts_the_approver_is_the_to_line_and_the_rest_are_cc(self):
        send_public_approval_email(request_for(self.actor), self.item)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['actor@example.com'])
        self.assertEqual(mail.outbox[0].cc, ['wide@example.com'])

    def test_contact_who_is_approver_or_curator_is_listed_once(self):
        meta = {'name': 'pub', 'authors': [{'email': 'actor@example.com'}, {'email': 'wide@example.com'}]}
        self.item.live_metadata = meta
        self.item.save()
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual(mail.outbox[0].to, ['wide@example.com'])
        self.assertEqual(mail.outbox[0].cc, ['actor@example.com'])

    def test_send_failure_returns_false_and_never_raises(self):
        from unittest.mock import patch
        with patch('pipes.notification.helpers.plan.EmailMessage.send',
                   side_effect=RuntimeError('smtp down')):
            with self.assertLogs('pipes.notification.helpers.sender', level='ERROR'):
                ok = send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertFalse(ok)

    def test_blank_approver_email_still_sends_to_the_contacts_with_the_curators_cced(self):
        self.actor.email = ''
        self.actor.save()
        ok = send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertTrue(ok)
        self.assertEqual(sorted(mail.outbox[0].to), ['a@example.org', 'b@example.org'])
        self.assertEqual(mail.outbox[0].cc, ['wide@example.com'])

    def test_with_no_curators_and_no_approver_email_the_contacts_become_the_to_line(self):
        self.actor.email = ''
        self.actor.save()
        self.cc_curator.is_active = False
        self.cc_curator.save()
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual(sorted(mail.outbox[0].to), ['a@example.org', 'b@example.org'])
        self.assertEqual(mail.outbox[0].cc, [])


class PublicApprovalSubmitterAndUngroupedTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.actor = make_user('actor')
        bind(self.actor, self.catalog, 'Curator')
        self.submitter = make_user('submitter')
        meta = {'name': 'pub', 'authors': [{'email': 'a@example.org'}]}
        self.item = make_catalog_item(
            self.catalog, make_master('pub', metadata=meta), status=S.PUBLISHED, approved_public=True)
        self.item.created_by = self.submitter
        self.item.save()

    def test_submitter_is_cced_when_newly_public(self):
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])
        self.assertEqual(sorted(mail.outbox[0].cc), ['actor@example.com', 'submitter@example.com'])

    def test_submitter_is_not_offered_without_the_flag(self):
        send_public_approval_email(request_for(self.actor), self.item)
        self.assertEqual(mail.outbox[0].to, ['actor@example.com'])
        self.assertEqual(mail.outbox[0].cc, [])

    def test_submitter_who_is_the_approver_is_not_also_cced(self):
        self.item.created_by = self.actor
        self.item.save()
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])
        self.assertEqual(mail.outbox[0].cc, ['actor@example.com'])

    def test_deactivated_submitter_is_skipped(self):
        self.submitter.is_active = False
        self.submitter.save()
        send_public_approval_email(request_for(self.actor), self.item, notify_contacts=True)
        self.assertNotIn('submitter@example.com', mail.outbox[0].cc)

    def test_ungrouped_item_addresses_the_ungrouped_section_curators(self):
        from pipes.catalog.models import CatalogUngroupedScope
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        bind(make_user('scoped'), scope, 'Curator')
        send_public_approval_email(request_for(self.actor), self.item)
        self.assertIn('scoped@example.com', mail.outbox[0].cc)

    def test_grouped_item_does_not_address_the_ungrouped_section_curators(self):
        from pipes.catalog.models import CatalogUngroupedScope
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        bind(make_user('scoped'), scope, 'Curator')
        self.item.group = make_group(self.catalog, 'G')
        self.item.save()
        send_public_approval_email(request_for(self.actor), self.item)
        self.assertNotIn('scoped@example.com', mail.outbox[0].to + mail.outbox[0].cc)


class PublicApprovalPlanTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.actor = make_user('actor')
        bind(self.actor, self.catalog, 'Curator')
        bind(make_user('wide'), self.catalog, 'Curator')
        self.submitter = make_user('submitter')
        meta = {'name': 'pub', 'authors': [{'email': 'a@example.org'}]}
        self.item = make_catalog_item(
            self.catalog, make_master('pub', metadata=meta), status=S.PUBLISHED, approved_public=True)
        self.item.created_by = self.submitter
        self.item.save()

    def groups(self, groups):
        return {g.key: g for g in groups}

    def test_approver_is_ticked_by_default_and_the_others_are_not(self):
        plan = build_public_approval_plan(request_for(self.actor), self.item)
        approver = self.groups(plan.to)['approver']
        self.assertEqual([g.key for g in plan.to], ['approver'])
        self.assertEqual(approver.addresses, ['actor@example.com'])
        self.assertTrue(approver.default_ticked)
        self.assertFalse(approver.fixed)
        other = plan.cc
        self.assertEqual([g.addresses for g in other], [['wide@example.com']])
        self.assertFalse(any(g.default_ticked or g.fixed for g in other))
        self.assertTrue(plan.html)

    def test_contacts_are_the_to_group_and_the_submitter_a_cc_group_only_when_newly_public(self):
        plan = build_public_approval_plan(request_for(self.actor), self.item, notify_contacts=True)
        self.assertEqual([(g.key, g.addresses, g.role) for g in plan.to], [('contacts', ['a@example.org'], 'Contact')])
        self.assertEqual(self.groups(plan.cc)['approver'].addresses, ['actor@example.com'])
        submitter = self.groups(plan.cc)['submitter']
        self.assertEqual(submitter.addresses, ['submitter@example.com'])
        self.assertFalse(submitter.default_ticked)
        self.assertFalse(any(g.default_ticked for g in plan.to))

    def test_admins_are_cced_with_their_own_tag_and_curators_listed_after_them(self):
        bind(make_user('boss'), self.catalog, 'Admin')
        plan = build_public_approval_plan(request_for(self.actor), self.item)
        self.assertEqual([(g.role, g.addresses[0]) for g in plan.cc if g.role != 'Approver'],
                         [('Admin', 'boss@example.com'), ('Curator', 'wide@example.com')])

    def test_an_admin_of_another_group_is_not_cced(self):
        other = make_group(self.catalog, 'Other')
        self.item.group = make_group(self.catalog, 'Mine')
        self.item.save()
        bind(make_user('elsewhere'), other, 'Admin')
        plan = build_public_approval_plan(request_for(self.actor), self.item)
        self.assertNotIn('elsewhere@example.com', [a for g in plan.cc for a in g.addresses])

    def test_curator_without_email_is_left_out_and_nobody_gives_none(self):
        user = make_user('lonely')
        user.email = ''
        user.save()
        self.item.catalog = make_catalog('Empty')
        self.item.group = None
        self.item.live_metadata = {'name': 'x'}
        self.assertIsNone(build_public_approval_plan(request_for(user), self.item))
