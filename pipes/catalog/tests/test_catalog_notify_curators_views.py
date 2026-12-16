from django.core import mail
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


def pending(catalog, name, group=None, kind='catalog_model'):
    return make_catalog_item(
        catalog, make_master(name, kind=kind), status='uncurated', group=group)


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
