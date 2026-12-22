from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)
from pipes.notification.helpers.intake.curation_requested import build_curation_requested_plan
from pipes.notification.helpers.plan import safe_build, send_plans


def send_curation_requested_emails(request, item):
    """Build and send in false mode (everyone), returning how many messages went out."""
    before = len(mail.outbox)
    plan = safe_build(build_curation_requested_plan, request, item)
    send_plans([plan] if plan else [], set(), None)
    return len(mail.outbox) - before


class CurationRequestedEmailTests(TestCase):
    def setUp(self):
        make_roles()
        self.submitter = make_user('sub')
        self.catalog = make_catalog('Grid Catalog')
        self.group = make_group(self.catalog, 'Transmission')
        self.cat_curator = make_user('catcur')
        self.group_curator = make_user('grpcur')
        bind(self.cat_curator, self.catalog, 'Curator')
        bind(self.group_curator, self.group, 'Curator')
        self.item = make_catalog_item(self.catalog, make_master('Model One', owner=self.submitter), group=self.group)

    def _request(self):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        request.user = self.submitter
        return request

    def test_curation_requested_goes_to_catalog_and_group_curators(self):
        sent = send_curation_requested_emails(self._request(), self.item)
        self.assertEqual(sent, 1)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(sorted(message.to), ['catcur@example.com', 'grpcur@example.com'])
        self.assertEqual((message.cc, message.bcc), ([], []))
        # every curator is named in the body so each sees who else was asked
        self.assertIn('catcur@example.com', message.body)
        self.assertIn('grpcur@example.com', message.body)
        self.assertIn('Model One', mail.outbox[0].subject)
        self.assertIn('Transmission', mail.outbox[0].body)
        self.assertIn(f'/catalog/models/{self.item.pk}/', mail.outbox[0].body)

    def test_no_group_notifies_catalog_curators_only(self):
        self.item.group = None
        self.item.save()
        self.assertEqual(send_curation_requested_emails(self._request(), self.item), 1)
        self.assertEqual(mail.outbox[0].to, ['catcur@example.com'])

    def test_submitter_who_is_curator_is_excluded(self):
        bind(self.submitter, self.catalog, 'Curator')
        send_curation_requested_emails(self._request(), self.item)
        self.assertNotIn('sub@example.com', mail.outbox[0].to + [mail.outbox[0].body])

    def test_curator_of_both_scopes_gets_one_email(self):
        bind(self.cat_curator, self.group, 'Curator')
        self.assertEqual(send_curation_requested_emails(self._request(), self.item), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ['catcur@example.com', 'grpcur@example.com'])

    def test_deactivated_and_blank_email_curators_skipped(self):
        self.cat_curator.is_active = False
        self.cat_curator.save()
        self.group_curator.email = ''
        self.group_curator.save()
        self.assertEqual(send_curation_requested_emails(self._request(), self.item), 0)
        self.assertEqual(mail.outbox, [])

    def test_send_failure_returns_zero_and_never_raises(self):
        with patch('pipes.notification.helpers.plan.EmailMessage.send', side_effect=RuntimeError('smtp down')):
            with self.assertLogs('pipes.notification.helpers.sender', level='ERROR'):
                sent = send_curation_requested_emails(self._request(), self.item)
        self.assertEqual(sent, 0)


class CurationRequestedHardeningTests(CurationRequestedEmailTests):
    def test_ungrouped_item_also_asks_ungrouped_scope_curators(self):
        from pipes.catalog.models import CatalogUngroupedScope
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        scoped = make_user('scoped')
        bind(scoped, scope, 'Curator')
        self.item.group = None
        self.item.save()
        send_curation_requested_emails(self._request(), self.item)
        self.assertEqual(sorted(mail.outbox[0].to), ['catcur@example.com', 'scoped@example.com'])

    def test_grouped_item_does_not_ask_ungrouped_scope_curators(self):
        from pipes.catalog.models import CatalogUngroupedScope
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        bind(make_user('scoped'), scope, 'Curator')
        send_curation_requested_emails(self._request(), self.item)
        self.assertNotIn('scoped@example.com', mail.outbox[0].to)

    def test_rendering_failure_never_raises(self):
        with patch('pipes.notification.helpers.intake.curation_requested.render_to_string', side_effect=RuntimeError('tpl')):
            with self.assertLogs('pipes.notification.helpers.plan', level='ERROR'):
                self.assertEqual(send_curation_requested_emails(self._request(), self.item), 0)

    def test_plain_text_is_not_html_escaped(self):
        self.submitter.last_name = "O'Brien"
        self.submitter.save()
        send_curation_requested_emails(self._request(), self.item)
        self.assertNotIn('&#x27;', mail.outbox[0].body)


class CurationRequestedPlanTests(CurationRequestedEmailTests):
    def test_one_unticked_group_per_curator_without_body_preview(self):
        plan = build_curation_requested_plan(self._request(), self.item)
        self.assertEqual(sorted(g.addresses[0] for g in plan.to), ['catcur@example.com', 'grpcur@example.com'])
        self.assertTrue(all(not g.fixed and not g.default_ticked for g in plan.to))
        self.assertFalse(plan.preview_body)
        self.assertEqual(plan.cc, [])

    def test_no_curators_gives_none(self):
        self.cat_curator.is_active = False
        self.cat_curator.save()
        self.group_curator.is_active = False
        self.group_curator.save()
        self.assertIsNone(build_curation_requested_plan(self._request(), self.item))
