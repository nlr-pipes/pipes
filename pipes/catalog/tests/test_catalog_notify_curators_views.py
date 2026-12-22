from django.core import mail
from django.test import TestCase, override_settings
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

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_non_superuser_outside_prod_sees_that_nobody_is_emailed_and_cannot_send(self):
        self.client.force_login(self.admin)
        text = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk])).content.decode()
        self.assertIn('data-ep-blocked', text)
        self.assertIn('not sent from this environment', text)
        self.assertNotIn(' checked', text.split('name="recipients"', 1)[1].split('>', 1)[0])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_superuser_outside_prod_gets_unticked_enabled_boxes(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        text = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk])).content.decode()
        box = text.split('name="recipients"', 1)[1].split('>', 1)[0]
        self.assertNotIn('checked', box)
        self.assertNotIn('disabled', box)
        self.assertIn('Tick the curators to remind', text)
        self.assertNotIn('data-ep-blocked', text)

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_shows_every_curator_ticked_and_locked(self):
        self.client.force_login(self.admin)
        text = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk])).content.decode()
        box = text.split('name="recipients"', 1)[1].split('>', 1)[0]
        self.assertIn('checked', box)
        self.assertIn('disabled', box)
        self.assertIn('Every curator below will be emailed', text)

    def test_two_curators_of_a_group_get_one_shared_email_with_both_in_to(self):
        second = make_user('gcur2')
        bind(second, self.group, 'Curator')
        self.client.force_login(self.admin)
        text = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk])).content.decode()
        self.assertEqual(text.count('<pre class="rp-body">'), 1)  # one email, not one per curator
        self.client.post(reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ['gcur2@example.com', 'gcur@example.com'])

    def test_non_admin_forbidden_preview(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_the_email_preview(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        text = resp.content.decode()
        self.assertIn('gcur@example.com', text)
        self.assertIn('Curation reminder: Cat', text)
        self.assertIn('i1', text)  # the full body, with the waiting item
        self.assertNotIn('data-ep-empty', text)
        self.assertIn('Remind the curators of', text)
        self.assertIn('1 item is waiting for review, across 1 curator', ' '.join(text.split()))  # one global number
        # $el is the clicked checkbox inside a @change handler, so the boxes are found through a ref
        self.assertIn('x-ref="root"', text)
        self.assertIn('this.$refs.root.querySelectorAll', text)
        self.assertNotIn('$el.querySelectorAll', text)
        self.assertNotIn('rp-count', text)  # no per-curator badge
        self.assertIn('x-for="e in emails"', text)  # the To line follows the ticked boxes
        self.assertNotIn('Sample', text)
        self.assertNotIn('Each person gets their own copy', text)
        self.assertIn('x-for="e in emails"', text)
        self.assertEqual(mail.outbox, [])

    def test_preview_says_so_when_items_wait_but_no_curator(self):
        bare = make_group(self.catalog, 'G2')
        pending(self.catalog, 'i3', group=bare)
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, bare.pk]))
        self.assertIn('data-ep-empty', resp.content.decode())
        self.assertIn('no member of this section', resp.content.decode())

    def test_preview_says_so_when_nothing_needs_curation(self):
        bare = make_group(self.catalog, 'G4')
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, bare.pk]))
        self.assertIn('data-ep-empty', resp.content.decode())
        self.assertIn('Nothing in', resp.content.decode())

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_nothing_ticked_sends_nothing(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]), follow=True)
        self.assertEqual(mail.outbox, [])
        self.assertTrue(any('No email was sent' in str(m) for m in resp.context['messages']))

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_ticked_curator_and_stranger(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        self.client.post(
            reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]),
            {'recipients': ['gcur@example.com', 'evil@example.com']})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['gcur@example.com'])

    def test_non_admin_forbidden_preview_still_writes_nothing(self):
        self.client.force_login(self.other)
        self.client.post(reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, self.group.pk]))
        self.assertEqual(mail.outbox, [])

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_group_notify_curators_send', args=[self.catalog.pk, self.group.pk]),
            follow=True,
        )
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m).startswith('Emails sent to 1 curator in "G1"') for m in messages))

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

    def test_admin_gets_the_email_preview(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('ucur@example.com', resp.content.decode())
        self.assertIn('i2', resp.content.decode())

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_ticked_curator_gets_the_reminder(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        self.client.post(reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]),
                         {'recipients': ['ucur@example.com']})
        self.assertEqual([m.to for m in mail.outbox], [['ucur@example.com']])

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]), follow=True)
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any(str(m).startswith('Emails sent to 1 curator in "Ungrouped Items"') for m in messages))

    def test_non_admin_forbidden_send(self):
        self.client.force_login(self.other)
        resp = self.client.post(reverse('catalog_ungrouped_notify_curators_send', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)


class ReminderModalCsrfTest(NotifyViewsBase):
    """The modal's own form carries the token the script posts with (ADR 0044)."""

    def test_manage_page_modal_form_renders_a_csrf_token_and_posts_through_enforcement(self):
        import re
        from django.test import Client
        group = make_group(self.catalog, 'G9')
        curator = make_user('csrfcur')
        bind(curator, group, 'Curator')
        pending(self.catalog, 'csrf-item', group=group)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        html = client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode()
        form = re.search(r'<form[^>]*id="notify-curators-form"[^>]*>(.*?)</form>', html, re.S).group(1)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', form).group(1)
        resp = client.post(
            reverse('catalog_group_notify_curators_preview', args=[self.catalog.pk, group.pk]),
            {'csrfmiddlewaretoken': token})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('csrfcur@example.com', resp.content.decode())
