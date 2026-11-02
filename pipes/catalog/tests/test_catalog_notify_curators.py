from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.notify import resolve_curator_notifications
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
        content_type=__import__('django.contrib.contenttypes.models', fromlist=['ContentType']).ContentType.objects.get_for_model(resource),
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
            status=CatalogCurationItem.Status.CURATED, approved_public=False)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_curated_approved).update(
            status=CatalogCurationItem.Status.CURATED, approved_public=True)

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
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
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
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
        from django.core import mail
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        send_notification_email(self._request(), self.catalog, notification, require_public_approval=True)
        self.assertIn('Approved for Public', mail.outbox[0].body)

    @patch('pipes.catalog.notify.send_mail', side_effect=Exception('smtp down'))
    def test_send_failure_returns_false_not_raises(self, _mock):
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertFalse(ok)
