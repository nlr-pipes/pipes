from django.core import mail
from django.test import override_settings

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

    def test_false_mode_sends_to_every_contact_whatever_is_posted(self):
        one = make_master('n4', owner=self.admin, metadata=authored('n4', 'a@example.org', 'b@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'notify': '0', 'recipients': ['a@example.org']})
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['a@example.org', 'b@example.org'])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_nothing_ticked_adds_and_sends_nothing(self):
        from pipes.catalog.models import CatalogItem
        one = make_master('n5', owner=self.admin, metadata=authored('n5', 'a@example.org'))
        self.client.force_login(self.admin)
        resp = self.client.post(self.add_url(), {'entity_ids': [one.pk]}, follow=True)
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=one).exists())
        self.assertEqual(mail.outbox, [])
        self.assertIn('No email was sent', ' '.join(str(m) for m in resp.context['messages']))

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_non_superuser_outside_prod_sends_nothing_even_if_ticked(self):
        one = make_master('n6b', owner=self.admin, metadata=authored('n6b', 'a@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'recipients': ['a@example.org']})
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_ticked_contact_gets_digest_with_admin_cced(self):
        self.admin.is_superuser = True
        self.admin.save()
        one = make_master('n6', owner=self.admin, metadata=authored('n6', 'a@example.org', 'b@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'recipients': ['a@example.org', 'evil@example.org']})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])
        self.assertEqual(mail.outbox[0].cc, ['admin@example.com'])

    def test_preview_lists_every_digest_and_adds_nothing(self):
        from pipes.catalog.models import CatalogItem
        one = make_master('n7', owner=self.admin, metadata=authored('n7', 'a@example.org', 'b@example.org'))
        self.client.force_login(self.admin)
        resp = self.client.post(self.add_url(), {'entity_ids': [one.pk], 'preview': '1'})
        self.assertEqual(resp.status_code, 200)
        text = resp.content.decode()
        self.assertIn('a@example.org', text)
        self.assertIn('b@example.org', text)
        self.assertIn('Preview as', text)
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog, entity=one).exists())
        self.assertEqual(mail.outbox, [])

    def test_preview_without_contacts_says_no_email(self):
        one = make_master('n8', owner=self.admin, metadata={'name': 'n8'})
        self.client.force_login(self.admin)
        resp = self.client.post(self.add_url(), {'entity_ids': [one.pk], 'preview': '1'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('no contacts', resp.content.decode())

    def test_preview_refused_for_a_non_admin(self):
        one = make_master('n9', owner=self.admin, metadata=authored('n9', 'a@example.org'))
        self.client.force_login(self.curator)
        self.assertEqual(self.client.post(self.add_url(), {'entity_ids': [one.pk], 'preview': '1'}).status_code, 403)

    def test_preview_refuses_a_master_already_in_the_catalog_or_retired(self):
        from pipes.catalog.tests.factories import make_catalog_item
        held = make_master('r1', owner=self.admin, metadata=authored('r1', 'a@example.org'))
        make_catalog_item(self.catalog, held)
        retired = make_master('r2', owner=self.admin, metadata=authored('r2', 'a@example.org'))
        retired.is_active = False
        retired.save()
        self.client.force_login(self.admin)
        for entity in (held, retired):
            resp = self.client.post(self.add_url(), {'entity_ids': [entity.pk], 'preview': '1'})
            self.assertEqual(resp.status_code, 400, entity.name)
            self.assertTrue(resp.content.strip())
