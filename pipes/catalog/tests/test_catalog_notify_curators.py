from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import RequestFactory, TestCase
from django.urls import reverse

from pipes.catalog.helpers.notify import (
    CuratorNotification, NotifyItem, UNGROUPED_SECTION_LABEL,
    resolve_curator_notifications, send_notification_email,
)
from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


def change_master(entity):
    version = entity.current_version
    version.metadata = dict(version.metadata, description='changed upstream')
    version.save()


def curated(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='version_curated', group=group)


def pending(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='curation_required', group=group)


def ids(notification):
    return {ni.item.pk for ni in notification.items}


class ResolveCuratorNotificationsQualifyingTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.curator = make_user('cur')
        bind(self.curator, self.catalog, 'Curator')

    def test_notify_includes_pending_and_master_changed(self):
        pend = pending(self.catalog, 'pend')
        changed = curated(self.catalog, 'changed')
        change_master(changed.entity)
        curated(self.catalog, 'plain')
        notifications = resolve_curator_notifications(self.catalog)
        self.assertEqual(len(notifications), 1)
        self.assertEqual(ids(notifications[0]), {pend.pk, changed.pk})
        reasons = {ni.item.pk: ni.reason for ni in notifications[0].items}
        self.assertEqual(reasons, {pend.pk: 'pending', changed.pk: 'master_changed'})

    def test_notify_excludes_curated_not_public(self):
        curated(self.catalog, 'curated-not-public')
        self.assertEqual(resolve_curator_notifications(self.catalog), [])

    def test_notify_excludes_archived(self):
        item = pending(self.catalog, 'gone')
        item.archived = True
        item.save()
        self.assertEqual(resolve_curator_notifications(self.catalog), [])


class ResolveCuratorNotificationsDedupTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.group = make_group(self.catalog, 'G1')
        self.item = pending(self.catalog, 'i1', group=self.group)
        self.loose = pending(self.catalog, 'loose')

    def test_notify_dedupes_multi_scope_curator(self):
        user = make_user('both')
        bind(user, self.catalog, 'Curator')
        bind(user, self.group, 'Curator')
        notifications = resolve_curator_notifications(self.catalog)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(len(matching), 1)
        self.assertEqual(len(matching[0].items), 2)

    def test_blank_email_curator_excluded(self):
        user = User.objects.create_user(username='noemail', email='', password='x')
        bind(user, self.catalog, 'Curator')
        self.assertFalse(any(n.user_id == user.pk for n in resolve_curator_notifications(self.catalog)))

    def test_ungrouped_items_resolved_without_persisted_scope_row(self):
        user = make_user('wide')
        bind(user, self.catalog, 'Curator')
        notifications = resolve_curator_notifications(self.catalog)
        labels = {ni.item.pk: ni.section_label for ni in notifications[0].items}
        self.assertEqual(labels[self.loose.pk], UNGROUPED_SECTION_LABEL)
        self.assertEqual(labels[self.item.pk], 'G1')

    def test_group_scoped_curator_sees_only_their_group_items(self):
        user = make_user('gcur')
        bind(user, self.group, 'Curator')
        notifications = resolve_curator_notifications(self.catalog)
        self.assertEqual(ids(notifications[0]), {self.item.pk})

    def test_ungrouped_scoped_curator_sees_only_ungrouped_items(self):
        user = make_user('ucur')
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        bind(user, scope, 'Curator')
        notifications = resolve_curator_notifications(self.catalog)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(ids(matching[0]), {self.loose.pk})


class ScopeKwargTest(TestCase):
    def setUp(self):
        make_roles()
        self.catalog = make_catalog('Cat')
        self.group_a = make_group(self.catalog, 'GroupA')
        self.group_b = make_group(self.catalog, 'GroupB')
        self.item_a = pending(self.catalog, 'item-a', group=self.group_a)
        self.item_b = pending(self.catalog, 'item-b', group=self.group_b)
        self.item_loose = pending(self.catalog, 'item-loose')

    def test_notify_scope_group_uses_item_group_fk(self):
        wide = make_user('cwc')
        bind(wide, self.catalog, 'Curator')
        gac = make_user('gac')
        bind(gac, self.group_a, 'Curator')
        notifications = resolve_curator_notifications(self.catalog, scope=self.group_a)
        self.assertEqual({n.user_id for n in notifications}, {gac.pk})
        self.assertEqual(ids(notifications[0]), {self.item_a.pk})

    def test_ungrouped_scope_resolves_only_ungrouped_items(self):
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ugc = make_user('ugc')
        bind(ugc, scope, 'Curator')
        notifications = resolve_curator_notifications(self.catalog, scope=scope)
        self.assertEqual({n.user_id for n in notifications}, {ugc.pk})
        self.assertEqual(ids(notifications[0]), {self.item_loose.pk})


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

    def test_subject_and_team_bcc(self):
        send_notification_email(self._request(), self.catalog, self._notification())
        sent = mail.outbox[0]
        self.assertEqual(sent.subject, '[PIPES] Curation reminder: Test Catalog')
        self.assertEqual(sent.bcc, ['pipes@nlr.gov'])
        self.assertIn('Status: Curation Required', sent.body)

    def test_curated_item_with_pending_update_shows_both_statuses(self):
        item = make_catalog_item(self.catalog, make_master('Updating'), status='in_curation',
                                 live={'name': 'Updating'}, pending={'name': 'Updating'})
        send_notification_email(self._request(), self.catalog, self._notification(item=item))
        self.assertIn('Status: Version Curated, pending update: In Curation', mail.outbox[0].body)

    @patch('pipes.catalog.helpers.notify.EmailMessage.send', side_effect=Exception('smtp down'))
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


class NotifyViewsBase(TestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.other = make_user('other')


class CatalogGroupNotifyCuratorsViewTest(NotifyViewsBase):
    def setUp(self):
        super().setUp()
        self.group = make_group(self.catalog, 'G1')
        self.curator = make_user('gcur')
        bind(self.curator, self.group, 'Curator')
        pending(self.catalog, 'i1', group=self.group)

    def test_non_admin_forbidden_preview(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_counts(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['recipients'], 1)
        self.assertEqual(data['recipient_emails'], ['gcur@example.com'])
        self.assertEqual(data['items'], 1)
        self.assertEqual(data['section_items'], 1)

    def test_preview_counts_waiting_items_when_no_curator(self):
        bare = make_group(self.catalog, 'G2')
        pending(self.catalog, 'i3', group=bare)
        self.client.force_login(self.admin)
        data = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, bare.pk])).json()
        self.assertEqual(data['recipients'], 0)
        self.assertEqual(data['section_items'], 1)

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]),
            follow=True,
        )
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m) == 'Emails sent to 1 curator in "G1".' for m in messages))

    def test_non_admin_forbidden_send(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 403)


class CatalogUngroupedNotifyCuratorsViewTest(NotifyViewsBase):
    def setUp(self):
        super().setUp()
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.curator = make_user('ucur')
        bind(self.curator, self.scope, 'Curator')
        pending(self.catalog, 'i2')

    def test_non_admin_forbidden_preview(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_counts(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['recipients'], 1)
        self.assertEqual(data['recipient_emails'], ['ucur@example.com'])
        self.assertEqual(data['items'], 1)
        self.assertEqual(data['section_items'], 1)

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]), follow=True)
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m) == 'Emails sent to 1 curator in "Ungrouped Items".' for m in messages))

    def test_non_admin_forbidden_send(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)


class InactiveCuratorTest(TestCase):
    def test_deactivated_curator_is_not_emailed(self):
        make_roles()
        catalog = make_catalog('Cat')
        pending(catalog, 'waiting')
        active, inactive = make_user('active'), make_user('inactive')
        bind(active, catalog, 'Curator')
        bind(inactive, catalog, 'Curator')
        inactive.is_active = False
        inactive.save()
        emails = [n.user.email for n in resolve_curator_notifications(catalog)]
        self.assertEqual(emails, ['active@example.com'])
