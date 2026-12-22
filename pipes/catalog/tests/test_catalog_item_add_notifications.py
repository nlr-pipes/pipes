from django.core import mail
from django.test import override_settings
from django.urls import reverse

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
        self.assertEqual(len(mail.outbox), 2)  # one email per item, never one across items
        self.assertEqual([m.to for m in mail.outbox], [['a@example.org'], ['a@example.org']])
        self.assertTrue(all('group: Transmission' in m.body for m in mail.outbox))
        by_name = {('n1' if 'n1' in m.subject else 'n2'): m for m in mail.outbox}
        self.assertNotIn('n2', by_name['n1'].body)
        self.assertNotIn('n1', by_name['n2'].body)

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
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ['a@example.org', 'b@example.org'])
        self.assertEqual(mail.outbox[0].cc, ['admin@example.com'])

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
        self.client.post(self.add_url(), {'entity_ids': [one.pk], 'recipients': [
            f'e{one.pk}|a@example.org', 'a@example.org', 'evil@example.org']})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.org'])  # only the item-scoped tick counts
        self.assertEqual(mail.outbox[0].cc, ['admin@example.com'])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_a_contact_ticked_for_one_item_is_not_emailed_for_the_other(self):
        self.admin.is_superuser = True
        self.admin.save()
        one = make_master('n11', owner=self.admin, metadata=authored('n11', 'a@example.org'))
        two = make_master('n12', owner=self.admin, metadata=authored('n12', 'a@example.org'))
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [one.pk, two.pk], 'recipients': [f'e{two.pk}|a@example.org']})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('n12', mail.outbox[0].subject)

    def test_add_items_panel_is_one_step_with_a_note(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
        panel = html[html.index('id="item-picker-panel"'):]
        panel = panel[:panel.index('</form>')]
        for gone in ('data-email-preview', 'data-ep-review', 'ep-step2', 'The next step shows'):
            self.assertNotIn(gone, panel)
        self.assertIn('Add selected items', panel)
        self.assertIn('each item\'s contacts will be notified', panel)

    def test_panel_hides_notification_controls_from_a_non_superuser_in_every_environment(self):
        self.client.force_login(self.admin)
        for env in ('local', 'dev', 'stage', 'prod'):
            with self.subTest(env), override_settings(PIPES_ENVIRONMENT=env):
                html = self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
                self.assertNotIn('id="picker-notify"', html)
                self.assertNotIn('Notification controls', html)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_superuser_panel_shows_unticked_controls_outside_prod(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        html = self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
        self.assertIn('id="picker-notify"', html)
        self.assertIn('data-choose="1"', html)
        self.assertIn('Notification controls (Superuser only)', html)
        self.assertIn('Nothing is ticked by default', html)
        self.assertIn('Contacts of different items never share an email', html)

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_superuser_panel_in_prod_says_everyone_is_emailed(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        html = self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
        self.assertIn('data-choose="0"', html)
        self.assertIn('All notifications are enabled in production', html)

    def test_picker_rows_carry_their_contacts_for_the_controls(self):
        make_master('n10', owner=self.admin, metadata=authored('n10', 'A@Example.org'))
        self.client.force_login(self.admin)
        html = self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
        self.assertIn('data-contacts="a@example.org"', html)
        self.assertIn('data-item-name="n10"', html)

    def test_the_preview_post_is_no_longer_a_preview(self):
        from pipes.catalog.models import CatalogItem
        one = make_master('n7', owner=self.admin, metadata=authored('n7', 'a@example.org'))
        self.client.force_login(self.admin)
        resp = self.client.post(self.add_url(), {'entity_ids': [one.pk], 'preview': '1'})
        self.assertEqual(resp.status_code, 302)  # adds like any other post
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=one).exists())
