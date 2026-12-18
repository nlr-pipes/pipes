from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)
from pipes.notification.helpers.curation.recipients import UNGROUPED_SECTION_LABEL, resolve_curator_notifications


def change_master(entity):
    version = entity.current_version
    version.metadata = dict(version.metadata, description='changed upstream')
    version.save()


def curated(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='published', group=group)


def pending(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='uncurated', group=group)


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
