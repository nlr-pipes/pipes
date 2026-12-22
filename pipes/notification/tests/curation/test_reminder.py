from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase
from django.urls import reverse

from pipes.catalog.tests.factories import (
    make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)
from pipes.notification.helpers.curation.reminder import build_reminder_plans
from pipes.notification.helpers.plan import safe_build, send_plans
from pipes.notification.helpers.curation.recipients import (
    CuratorNotification, NotifyItem, UNGROUPED_SECTION_LABEL,
)


def send_notification_email(request, catalog, notification):
    """Build and send one curator's reminder in false mode; True when it went out."""
    before = len(mail.outbox)
    plans = safe_build(build_reminder_plans, request, catalog, [notification]) or []
    send_plans(plans, set(), None)
    return len(mail.outbox) > before


def pending(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='uncurated', group=group)


class SendNotificationEmailTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Test Catalog')
        self.user = make_user('cur')
        self.item = pending(self.catalog, 'My Dataset', kind='catalog_dataset')

    def _request(self):
        return RequestFactory().get('/')

    def _notification(self, reason='pending', item=None, label=UNGROUPED_SECTION_LABEL):
        return CuratorNotification(
            user=self.user,
            items=[NotifyItem(item=item or self.item, reason=reason, section_label=label)],
        )

    def test_sends_one_email_with_item_link_and_kind_label(self):
        ok = send_notification_email(self._request(), self.catalog, self._notification())
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['cur@example.com'])
        self.assertIn('Test Catalog', sent.subject)
        self.assertIn('My Dataset', sent.body)
        self.assertIn(reverse('mycatalog_dataset_detail', kwargs={'pk': self.item.pk}), sent.body)
        self.assertNotIn('Update available', sent.body)
        self.assertNotIn('Approved for Public', sent.body)

    def test_email_body_flags_update_available(self):
        send_notification_email(
            self._request(), self.catalog, self._notification(reason='master_changed'))
        self.assertIn('Update available to pull in.', mail.outbox[0].body)

    def test_subject_and_no_bcc(self):
        send_notification_email(self._request(), self.catalog, self._notification())
        sent = mail.outbox[0]
        self.assertEqual(sent.subject, '[PIPES] Curation reminder: Test Catalog')
        self.assertEqual(sent.bcc, [])
        self.assertIn('Status: Uncurated', sent.body)

    def test_curated_item_with_pending_update_shows_both_statuses(self):
        item = make_catalog_item(self.catalog, make_master('Updating'), status='in_curation',
                                 live={'name': 'Updating'}, pending={'name': 'Updating'})
        send_notification_email(self._request(), self.catalog, self._notification(item=item))
        self.assertIn('Status: Published, pending update: In Curation', mail.outbox[0].body)

    @patch('pipes.notification.helpers.plan.EmailMessage.send', side_effect=Exception('smtp down'))
    def test_send_failure_returns_false_not_raises(self, _mock):
        self.assertFalse(send_notification_email(self._request(), self.catalog, self._notification()))

    def test_sections_ordered_group_order_then_ungrouped_last(self):
        group_z = make_group(self.catalog, 'ZGroup', order=2)
        group_a = make_group(self.catalog, 'AGroup', order=1)
        item_z = pending(self.catalog, 'item-in-z', group=group_z)
        item_a = pending(self.catalog, 'item-in-a', group=group_a)
        notification = CuratorNotification(user=self.user, items=[
            NotifyItem(item=self.item, reason='pending', section_label=UNGROUPED_SECTION_LABEL),
            NotifyItem(item=item_z, reason='pending', section_label='ZGroup'),
            NotifyItem(item=item_a, reason='pending', section_label='AGroup'),
        ])
        self.assertTrue(send_notification_email(self._request(), self.catalog, notification))
        body = mail.outbox[0].body
        self.assertLess(body.index('AGroup'), body.index('ZGroup'))
        self.assertLess(body.index('ZGroup'), body.index(UNGROUPED_SECTION_LABEL))

    def test_subject_is_one_line(self):
        catalog = make_catalog('Two\nLines')
        item = pending(catalog, 'x')
        notification = self._notification(item=item)
        self.assertTrue(send_notification_email(self._request(), catalog, notification))
        self.assertNotIn('\n', mail.outbox[0].subject)


class ReminderPlanTest(SendNotificationEmailTest):
    def _two_curators(self, second_items=None):
        other = make_user('cur2')
        return [
            self._notification(),
            CuratorNotification(user=other, items=second_items or [
                NotifyItem(item=self.item, reason='pending', section_label=UNGROUPED_SECTION_LABEL)]),
        ]

    def test_curators_with_the_same_items_share_one_unticked_plan(self):
        plans = build_reminder_plans(self._request(), self.catalog, self._two_curators())
        self.assertEqual(len(plans), 1)
        plan = plans[0]
        self.assertEqual([g.addresses for g in plan.to], [['cur@example.com'], ['cur2@example.com']])
        self.assertTrue(all(not g.fixed and not g.default_ticked for g in plan.to))
        self.assertTrue(plan.preview_body and not plan.html and plan.cc == [])
        self.assertIn('My Dataset', plan.body)
        self.assertEqual(plan.subject, '[PIPES] Curation reminder: Test Catalog')

    def test_the_body_names_every_curator_so_each_knows_who_else_was_asked(self):
        plan = build_reminder_plans(self._request(), self.catalog, self._two_curators())[0]
        self.assertIn('cur, cur2', plan.body)

    def test_all_ticked_curators_get_one_message_with_everyone_in_to(self):
        plans = build_reminder_plans(self._request(), self.catalog, self._two_curators())
        send_plans(plans, set(), None)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ['cur2@example.com', 'cur@example.com'])
        self.assertEqual(mail.outbox[0].cc, [])
        self.assertEqual(mail.outbox[0].bcc, [])

    def test_curators_with_different_items_get_separate_messages(self):
        other_item = pending(self.catalog, 'Other Thing')
        second = [NotifyItem(item=other_item, reason='pending', section_label=UNGROUPED_SECTION_LABEL)]
        plans = build_reminder_plans(self._request(), self.catalog, self._two_curators(second))
        self.assertEqual(len(plans), 2)
        self.assertIn('My Dataset', plans[0].body)
        self.assertNotIn('Other Thing', plans[0].body)
        self.assertIn('Other Thing', plans[1].body)

    def test_curator_without_email_gets_no_plan(self):
        self.user.email = ''
        self.user.save()
        self.assertEqual(build_reminder_plans(self._request(), self.catalog, [self._notification()]), [])
