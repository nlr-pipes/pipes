from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.catalog.tests.factories import make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user
from pipes.notification.helpers.intake.added_by_admin import build_added_by_admin_plans
from pipes.notification.helpers.plan import safe_build, send_plans


def authored(name, *emails):
    return {'name': name, 'authors': [{'email': e} for e in emails]}


class AddedByAdminEmailTests(TestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('adm')
        self.catalog = make_catalog('Grid Catalog')

    def _item(self, name, *emails, kind='catalog_model', group=None):
        return make_catalog_item(
            self.catalog, make_master(name, kind=kind, metadata=authored(name, *emails)), group=group)

    def _send(self, items):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        request.user = self.admin
        before = len(mail.outbox)
        plans = safe_build(build_added_by_admin_plans, request, self.catalog, items) or []
        send_plans(plans, set(), None)
        return len(mail.outbox) - before

    def test_one_digest_per_contact_listing_their_items(self):
        one = self._item('One', 'a@example.org')
        two = self._item('Two', 'a@example.org', 'b@example.org', kind='catalog_dataset')
        self.assertEqual(self._send([one, two]), 2)
        by_to = {m.to[0]: m for m in mail.outbox}
        self.assertEqual(list(by_to), ['a@example.org', 'b@example.org'])
        self.assertIn('One', by_to['a@example.org'].body)
        self.assertIn('Two', by_to['a@example.org'].body)
        self.assertNotIn('One', by_to['b@example.org'].body)
        self.assertIn(f'/catalog/datasets/{two.pk}/', by_to['b@example.org'].body)
        self.assertEqual(by_to['a@example.org'].bcc, [])
        # the acting admin is CCed on every digest and the body says so
        for message in mail.outbox:
            self.assertEqual(message.cc, ['adm@example.com'])
            self.assertIn('CCed', message.body)
            self.assertIn('adm@example.com', message.body)

    def test_two_items_same_owner_one_email(self):
        items = [self._item('One', 'a@example.org'), self._item('Two', 'A@example.org')]
        self.assertEqual(self._send(items), 1)
        self.assertIn('2 items', mail.outbox[0].subject)

    def test_item_with_no_contacts_sends_nothing(self):
        self.assertEqual(self._send([self._item('One')]), 0)
        self.assertEqual(mail.outbox, [])

    def test_acting_admin_excluded_even_if_contact(self):
        self.assertEqual(self._send([self._item('One', 'adm@example.com', 'a@example.org')]), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])
        self.assertEqual(mail.outbox[0].cc, ['adm@example.com'])

    def test_lists_the_group(self):
        group = make_group(self.catalog, 'Transmission')
        self._send([self._item('One', 'a@example.org', group=group)])
        self.assertIn('group: Transmission', mail.outbox[0].body)

    def test_send_failure_returns_fewer_and_never_raises(self):
        items = [self._item('One', 'a@example.org', 'b@example.org')]
        with patch('pipes.notification.helpers.plan.EmailMessage.send', side_effect=RuntimeError('down')):
            with self.assertLogs('pipes.notification.helpers.sender', level='ERROR'):
                self.assertEqual(self._send(items), 0)


class AddedByAdminHardeningTests(AddedByAdminEmailTests):
    def test_plain_text_is_not_html_escaped(self):
        self.catalog.name = "R&D's"
        self.catalog.save()
        self._send([self._item("A & B", 'a@example.org')])
        self.assertNotIn('&amp;', mail.outbox[0].subject + mail.outbox[0].body)
        self.assertNotIn('&#x27;', mail.outbox[0].subject + mail.outbox[0].body)

    def test_rendering_failure_never_raises(self):
        item = self._item('One', 'a@example.org')
        with patch('pipes.notification.helpers.intake.added_by_admin.render_to_string', side_effect=RuntimeError('tpl')):
            with self.assertLogs('pipes.notification.helpers.plan', level='ERROR'):
                self.assertEqual(self._send([item]), 0)


    def test_admin_without_email_is_not_cced_and_body_does_not_claim_it(self):
        self.admin.email = ''
        self.admin.save()
        self._send([self._item('One', 'a@example.org')])
        self.assertEqual(mail.outbox[0].cc, [])
        self.assertNotIn('CCed', mail.outbox[0].body)


class AddedByAdminPlanTests(AddedByAdminEmailTests):
    def _plans(self, items):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        request.user = self.admin
        return build_added_by_admin_plans(request, self.catalog, items)

    def test_one_plan_per_contact_with_item_count_and_admin_fixed_in_cc(self):
        items = [self._item('One', 'a@example.org', 'b@example.org'), self._item('Two', 'a@example.org')]
        plans = self._plans(items)
        self.assertEqual([p.to[0].addresses for p in plans], [['a@example.org'], ['b@example.org']])
        self.assertTrue(all(not p.to[0].fixed and not p.to[0].default_ticked for p in plans))
        self.assertIn('2 items', plans[0].to[0].label)
        self.assertIn('1 item', plans[1].to[0].label)
        for plan in plans:
            self.assertEqual([(g.fixed, g.addresses) for g in plan.cc], [(True, ['adm@example.com'])])

    def test_admin_without_email_has_no_cc_group(self):
        self.admin.email = ''
        self.admin.save()
        self.assertEqual(self._plans([self._item('One', 'a@example.org')])[0].cc, [])

    def test_no_contacts_gives_no_plans(self):
        self.assertEqual(self._plans([self._item('One')]), [])

    def test_unsaved_items_get_placeholder_links(self):
        from pipes.catalog.models import CatalogItem
        saved = self._item('One', 'a@example.org')
        unsaved = CatalogItem(catalog=self.catalog, entity=saved.entity, pending_metadata=saved.pending_metadata)
        plan = self._plans([unsaved])[0]
        self.assertIn('appears once it exists', plan.body)
