from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.helpers.notify import resolve_curator_notifications
from pipes.domain.models import Entity, EntityVersion


def make_item(name='item', kind='catalog_model'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev)


def bind_curator(resource, user):
    role = AccessRole.objects.get(name='Curator')
    group = AccessGroup.objects.create(name=f'curators-{resource.pk}-{user.pk}')
    GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group,
        content_type=ContentType.objects.get_for_model(resource),
        object_id=resource.pk,
    )
    return group


class ResolveCuratorNotificationsStatusFilterTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.curator = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        bind_curator(self.catalog, self.curator)
        self.item_uncurated = make_item('uncurated')
        self.item_in_curation = make_item('in_curation')
        self.item_curated_not_approved = make_item('curated_not_approved')
        self.item_curated_approved = make_item('curated_approved')
        self.catalog.items.set([
            self.item_uncurated, self.item_in_curation,
            self.item_curated_not_approved, self.item_curated_approved,
        ])
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_in_curation).update(
            status=CatalogCurationItem.Status.IN_CURATION)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_curated_not_approved).update(
            status=CatalogCurationItem.Status.CURATED)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_curated_approved).update(
            status=CatalogCurationItem.Status.CURATED)
        CatalogItem.objects.filter(pk=self.item_curated_approved.pk).update(approved_public=True)

    def test_default_excludes_curated_items(self):
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        item_ids = {ni.curation_item.item_id for ni in notifications[0].items}
        self.assertEqual(item_ids, {self.item_uncurated.pk, self.item_in_curation.pk})

    def test_require_public_approval_adds_curated_not_approved_only(self):
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=True)
        item_ids = {ni.curation_item.item_id for ni in notifications[0].items}
        self.assertEqual(
            item_ids,
            {self.item_uncurated.pk, self.item_in_curation.pk, self.item_curated_not_approved.pk},
        )
        self.assertNotIn(self.item_curated_approved.pk, item_ids)


class ResolveCuratorNotificationsDedupAndExclusionTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='G1')
        self.item = make_item('i1')
        self.catalog.items.set([self.item])
        self.group.items.set([self.item])

    def test_catalog_wide_and_group_curator_same_user_gets_one_entry(self):
        user = User.objects.create_user(username='both', email='both@example.com', password='x')
        bind_curator(self.catalog, user)
        bind_curator(self.group, user)
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(len(matching), 1)
        self.assertEqual(len(matching[0].items), 1)

    def test_blank_email_curator_excluded(self):
        user = User.objects.create_user(username='noemail', email='', password='x')
        bind_curator(self.catalog, user)
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        self.assertFalse(any(n.user_id == user.pk for n in notifications))

    def test_ungrouped_items_resolved_without_persisted_scope_row(self):
        user = User.objects.create_user(username='wide', email='wide@example.com', password='x')
        bind_curator(self.catalog, user)
        ungrouped_item = make_item('ungrouped')
        self.catalog.items.add(ungrouped_item)
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk][0]
        item_ids = {ni.curation_item.item_id for ni in matching.items}
        self.assertIn(ungrouped_item.pk, item_ids)


class ResolveCuratorNotificationsScopeIsolationTest(TestCase):
    """A curator scoped to exactly one CatalogGroup, or to the catalog's
    CatalogUngroupedScope, must see only that scope's qualifying items —
    never another group's or the other scope's items."""

    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='GroupB')
        self.item_a = make_item('item-a')
        self.item_b = make_item('item-b')
        self.item_ungrouped = make_item('item-ungrouped')
        self.catalog.items.set([self.item_a, self.item_b, self.item_ungrouped])
        self.group_a.items.set([self.item_a])
        self.group_b.items.set([self.item_b])

    def test_group_scoped_curator_sees_only_own_group_items(self):
        user = User.objects.create_user(username='group-a-curator', email='ga@example.com', password='x')
        bind_curator(self.group_a, user)

        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(len(matching), 1)
        item_ids = {ni.curation_item.item_id for ni in matching[0].items}
        self.assertEqual(item_ids, {self.item_a.pk})

    def test_ungrouped_scoped_curator_sees_only_ungrouped_items(self):
        user = User.objects.create_user(username='ungrouped-curator', email='ug@example.com', password='x')
        ungrouped_scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        bind_curator(ungrouped_scope, user)

        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(len(matching), 1)
        item_ids = {ni.curation_item.item_id for ni in matching[0].items}
        self.assertEqual(item_ids, {self.item_ungrouped.pk})


class SendNotificationEmailTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Test Catalog')
        self.user = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        self.item = make_item('My Dataset', kind='catalog_dataset')
        self.catalog.items.set([self.item])
        self.curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)

    def _request(self):
        from django.test import RequestFactory
        return RequestFactory().get('/')

    def test_sends_one_email_with_item_link_and_kind_label(self):
        from pipes.catalog.helpers.notify import NotifyItem, CuratorNotification, send_notification_email
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertTrue(ok)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['cur@example.com'])
        self.assertIn('Test Catalog', sent.subject)
        self.assertIn('My Dataset', sent.body)
        self.assertIn(f'/catalogs/{self.catalog.pk}/items/{self.item.pk}/curate/', sent.body)

    def test_require_public_approval_note_included_only_when_flagged(self):
        from pipes.catalog.helpers.notify import NotifyItem, CuratorNotification, send_notification_email
        from django.core import mail
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        send_notification_email(self._request(), self.catalog, notification, require_public_approval=True)
        self.assertIn('Approved for Public', mail.outbox[0].body)

    @patch('pipes.catalog.helpers.notify.send_mail', side_effect=Exception('smtp down'))
    def test_send_failure_returns_false_not_raises(self, _mock):
        from pipes.catalog.helpers.notify import NotifyItem, CuratorNotification, send_notification_email
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertFalse(ok)


class SendNotificationEmailSectionOrderTest(TestCase):
    """Email sections render in catalog-group order (`order`, `name`), with
    Ungrouped Items last, regardless of the order items are appended to the
    notification."""

    def setUp(self):
        self.catalog = Catalog.objects.create(name='Ordered Catalog')
        self.user = User.objects.create_user(username='cur3', email='cur3@example.com', password='x')
        self.group_z = CatalogGroup.objects.create(catalog=self.catalog, name='ZGroup', order=2)
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='AGroup', order=1)
        self.item_z = make_item('item-in-z')
        self.item_a = make_item('item-in-a')
        self.item_ungrouped = make_item('item-loose')
        self.catalog.items.set([self.item_z, self.item_a, self.item_ungrouped])
        self.group_z.items.set([self.item_z])
        self.group_a.items.set([self.item_a])

    def _request(self):
        from django.test import RequestFactory
        return RequestFactory().get('/')

    def test_sections_ordered_group_order_then_ungrouped_last(self):
        from pipes.catalog.helpers.notify import NotifyItem, CuratorNotification, send_notification_email, UNGROUPED_SECTION_LABEL
        from django.core import mail

        curation_z = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_z)
        curation_a = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_a)
        curation_ungrouped = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_ungrouped)

        # Items deliberately appended out of expected order: Ungrouped,
        # ZGroup (order=2), then AGroup (order=1).
        notification = CuratorNotification(
            user=self.user,
            items=[
                NotifyItem(curation_item=curation_ungrouped, section_label=UNGROUPED_SECTION_LABEL),
                NotifyItem(curation_item=curation_z, section_label='ZGroup'),
                NotifyItem(curation_item=curation_a, section_label='AGroup'),
            ],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertTrue(ok)

        body = mail.outbox[0].body
        pos_a = body.index('AGroup')
        pos_z = body.index('ZGroup')
        pos_ungrouped = body.index(UNGROUPED_SECTION_LABEL)
        self.assertLess(pos_a, pos_z, 'AGroup (order=1) must render before ZGroup (order=2)')
        self.assertLess(pos_z, pos_ungrouped, 'Ungrouped Items must render last')


class ResolveCuratorNotificationsScopeKwargTest(TestCase):
    """The per-section notify buttons always call resolve_curator_notifications
    with `scope` set to one specific CatalogGroup or CatalogUngroupedScope —
    this must never resolve catalog-wide curators or another section's items."""

    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='GroupB')
        self.item_a = make_item('item-a')
        self.item_b = make_item('item-b')
        self.item_ungrouped = make_item('item-ungrouped')
        self.catalog.items.set([self.item_a, self.item_b, self.item_ungrouped])
        self.group_a.items.set([self.item_a])
        self.group_b.items.set([self.item_b])

    def test_group_scope_excludes_catalog_wide_curator(self):
        catalog_wide_curator = User.objects.create_user(username='cwc', email='cwc@example.com', password='x')
        bind_curator(self.catalog, catalog_wide_curator)
        group_a_curator = User.objects.create_user(username='gac', email='gac@example.com', password='x')
        bind_curator(self.group_a, group_a_curator)

        notifications = resolve_curator_notifications(self.catalog, require_public_approval=True, scope=self.group_a)
        recipient_ids = {n.user_id for n in notifications}
        self.assertEqual(recipient_ids, {group_a_curator.pk})
        item_ids = {ni.curation_item.item_id for n in notifications for ni in n.items}
        self.assertEqual(item_ids, {self.item_a.pk})

    def test_ungrouped_scope_resolves_only_ungrouped_items(self):
        ungrouped_scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugc', email='ugc@example.com', password='x')
        bind_curator(ungrouped_scope, ungrouped_curator)

        notifications = resolve_curator_notifications(self.catalog, require_public_approval=True, scope=ungrouped_scope)
        recipient_ids = {n.user_id for n in notifications}
        self.assertEqual(recipient_ids, {ungrouped_curator.pk})
        item_ids = {ni.curation_item.item_id for n in notifications for ni in n.items}
        self.assertEqual(item_ids, {self.item_ungrouped.pk})


class CatalogGroupNotifyCuratorsViewTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='G1')
        self.admin = User.objects.create_user(username='admin', password='x')
        admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        UserResourceBinding.objects.create(
            user=self.admin, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk, role=admin_role,
        )
        self.curator = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        bind_curator(self.group, self.curator)
        item = make_item('i1')
        self.catalog.items.set([item])
        self.group.items.set([item])

    def test_non_admin_forbidden_preview(self):
        other = User.objects.create_user(username='other', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_counts(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['recipients'], 1)
        self.assertEqual(data['recipient_emails'], ['cur@example.com'])
        self.assertEqual(data['items'], 1)

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]),
            follow=True,
        )
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m) == 'Emails sent to 1 curator in "G1".' for m in messages))

    def test_non_admin_forbidden_send(self):
        other = User.objects.create_user(username='other2', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 403)


class CatalogUngroupedNotifyCuratorsViewTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.admin = User.objects.create_user(username='admin2', password='x')
        admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        UserResourceBinding.objects.create(
            user=self.admin, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk, role=admin_role,
        )
        self.curator = User.objects.create_user(username='cur2', email='cur2@example.com', password='x')
        bind_curator(self.scope, self.curator)
        item = make_item('i2')
        self.catalog.items.set([item])

    def test_non_admin_forbidden_preview(self):
        other = User.objects.create_user(username='other', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_counts(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['recipients'], 1)
        self.assertEqual(data['recipient_emails'], ['cur2@example.com'])
        self.assertEqual(data['items'], 1)

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]),
            follow=True,
        )
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m) == 'Emails sent to 1 curator in "Ungrouped Items".' for m in messages))

    def test_non_admin_forbidden_send(self):
        other = User.objects.create_user(username='other2', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)
