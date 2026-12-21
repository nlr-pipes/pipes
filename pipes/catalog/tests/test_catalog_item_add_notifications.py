from django.core import mail

from pipes.catalog.tests.factories import make_catalog_item, make_group, make_master
from pipes.catalog.tests.test_catalog_item_add_remove_views import AddRemoveBase


def authored(name, *emails):
    return {'name': name, 'authors': [{'email': e} for e in emails]}


class AddNotificationTests(AddRemoveBase):
    def test_view_sends_after_commit_with_group_set(self):
        group = make_group(self.catalog, 'Transmission')
        one = make_master('n1', owner=self.admin, metadata=authored('n1', 'a@example.org'))
        two = make_master('n2', owner=self.admin, metadata=authored('n2', 'a@example.org'))
        self.client.force_login(self.admin)
        resp = self.client.post(self.add_url(), {'entity_ids': [one.pk, two.pk], 'group_id': group.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])
        self.assertIn('group: Transmission', mail.outbox[0].body)
        self.assertIn('n1', mail.outbox[0].body)
        self.assertIn('n2', mail.outbox[0].body)

    def test_failed_bulk_add_sends_nothing(self):
        fresh = make_master('n3', owner=self.admin, metadata=authored('n3', 'a@example.org'))
        make_catalog_item(self.catalog, self.master)  # self.master is already in the catalog
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [fresh.pk, self.master.pk]})
        self.assertEqual(mail.outbox, [])

    def test_add_without_notifying_sends_nothing_but_adds(self):
        from pipes.catalog.models import CatalogItem
        one = make_master('n4', owner=self.admin, metadata=authored('n4', 'a@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'notify': '0'})
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=one).exists())
        self.assertEqual(mail.outbox, [])

    def test_add_and_notify_sends(self):
        one = make_master('n5', owner=self.admin, metadata=authored('n5', 'a@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'notify': '1'})
        self.assertEqual(len(mail.outbox), 1)
