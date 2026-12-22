"""Preview and recipient choice for access invitations at every entry point (ADR 0044)."""
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessInvitation, GroupMembership, GroupResourceBinding, InvitationStatus
from pipes.access.tests.test_invitation_views import make_role
from pipes.catalog.models import Catalog, CatalogGroup, CatalogUngroupedScope


class DeliveryBase(TestCase):
    """A superuser inviting through each entry point; the superuser bypass keeps the setup small."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contrib_role = make_role('Contributor', 2)
        self.su = User.objects.create_superuser(username='su', email='su@x.com', password='p')
        self.client.force_login(self.su)
        self.group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.su, group=self.group, role=self.admin_role)
        self.catalog = Catalog.objects.create(name='Cat', created_by=self.su) if _has_created_by() else Catalog.objects.create(name='Cat')
        self.cgroup = CatalogGroup.objects.create(catalog=self.catalog, name='CG')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        for resource in (self.catalog, self.cgroup, self.scope):
            from django.contrib.contenttypes.models import ContentType
            GroupResourceBinding.objects.get_or_create(
                group=self.group, content_type=ContentType.objects.get_for_model(resource), object_id=resource.pk)
        self.inv = AccessInvitation.objects.create(
            email='new@x.org', token='tok-old', group=self.group, role=self.contrib_role, invited_by=self.su)

    def send_urls(self):
        """(name, url) of the send endpoint at every entry point that sends an invitation."""
        return [
            ('group page', reverse('access_group_invite_send', args=[self.group.pk, self.inv.pk])),
            ('superuser list', reverse('access_invitation_send', args=[self.inv.pk])),
            ('catalog', reverse('catalog_access_group_invite_send', args=[self.catalog.pk, self.group.pk, self.inv.pk])),
            ('catalog group', reverse('catalog_group_access_group_invite_send',
                                      args=[self.catalog.pk, self.cgroup.pk, self.group.pk, self.inv.pk])),
            ('ungrouped', reverse('catalog_ungrouped_access_group_invite_send',
                                  args=[self.catalog.pk, self.group.pk, self.inv.pk])),
        ]

    def reset(self):
        AccessInvitation.objects.filter(pk=self.inv.pk).update(token='tok-old', status=InvitationStatus.PENDING, sent_at=None)
        mail.outbox.clear()

    def all_text(self, resp):
        text = resp.content.decode()
        if resp.context is not None:
            text += ' '.join(str(m) for m in resp.context.get('messages', []))
        return text


def _has_created_by():
    return any(f.name == 'created_by' for f in Catalog._meta.get_fields())


class InvitationPreviewTest(DeliveryBase):
    def test_preview_at_every_entry_point_shows_the_email_and_changes_nothing(self):
        for name, url in self.send_urls():
            with self.subTest(name):
                self.reset()
                resp = self.client.post(url, {'preview': '1'})
                self.assertEqual(resp.status_code, 200)
                text = resp.content.decode()
                self.assertIn('new@x.org', text)
                self.assertIn("invited you to join PIPES", text.replace('&#x27;', "'").replace('&quot;', '"'))
                self.assertNotIn('tok-old', text)
                self.inv.refresh_from_db()
                self.assertEqual(self.inv.token, 'tok-old')
                self.assertEqual(self.inv.status, InvitationStatus.PENDING)
                self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_preview_layout_facts_notice_and_one_to_box(self):
        self.inv.first_name, self.inv.last_name = 'Nia', 'Park'
        self.inv.save()
        text = self.client.post(self.send_urls()[0][1], {'preview': '1'}).content.decode()
        flat = ' '.join(text.split())
        self.assertIn('Send the invitation to new@x.org', flat)
        self.assertIn('Nia Park', flat)
        self.assertIn('Team as Contributor', flat)  # where they will join, and in which role
        self.assertIn('14 days from sending', flat)
        self.assertIn('Tick the invitee to email them', flat)
        self.assertIn('you get the link to pass on yourself', flat)
        self.assertEqual(text.count('name="recipients"'), 1)
        self.assertEqual(text.count('<pre class="rp-body">'), 1)

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_preview_says_the_invitee_will_be_emailed_and_locks_the_box(self):
        text = self.client.post(self.send_urls()[0][1], {'preview': '1'}).content.decode()
        box = text.split('name="recipients"', 1)[1].split('>', 1)[0]
        self.assertIn('checked', box)
        self.assertIn('disabled', box)
        self.assertIn('The invitee will be emailed', text)

    def test_resend_preview_says_the_earlier_link_stops_working(self):
        AccessInvitation.objects.filter(pk=self.inv.pk).update(status=InvitationStatus.SENT)
        text = self.client.post(self.send_urls()[0][1], {'preview': '1'}).content.decode()
        self.assertIn('Resend the invitation to new@x.org', text)
        self.assertIn('earlier invitation link', text)

    def test_the_send_buttons_carry_a_short_title_and_no_long_note(self):
        html = self.client.get(reverse('access_invitation_list')).content.decode()
        self.assertIn('data-ep-title="Send invitation"', html)
        self.assertNotIn('data-ep-note', html)
        self.assertIn('css/email-preview.css', html)

    def test_preview_is_forbidden_to_a_user_who_may_not_send(self):
        outsider = User.objects.create_user(username='out', email='out@x.com', password='p')
        self.client.force_login(outsider)
        for name, url in self.send_urls():
            with self.subTest(name):
                self.reset()
                self.assertEqual(self.client.post(url, {'preview': '1'}).status_code, 403)
                self.inv.refresh_from_db()
                self.assertEqual(self.inv.token, 'tok-old')

    def test_preview_of_a_revoked_invitation_is_refused(self):
        AccessInvitation.objects.filter(pk=self.inv.pk).update(status=InvitationStatus.REVOKED)
        for name, url in self.send_urls():
            with self.subTest(name):
                resp = self.client.post(url, {'preview': '1'})
                self.assertEqual(resp.status_code, 204)  # the real send reports "can no longer be sent"


class InvitationSelectionTest(DeliveryBase):
    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_false_mode_always_emails_the_invitee(self):
        for name, url in self.send_urls():
            with self.subTest(name):
                self.reset()
                self.client.post(url)
                self.assertEqual([m.to for m in mail.outbox], [['new@x.org']])
                self.inv.refresh_from_db()
                self.assertEqual(self.inv.status, InvitationStatus.SENT)
                self.assertIn(self.inv.token, mail.outbox[0].body)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_ticked_invitee_is_emailed(self):
        for name, url in self.send_urls():
            with self.subTest(name):
                self.reset()
                self.client.post(url, {'recipients': ['new@x.org']})
                self.assertEqual([m.to for m in mail.outbox], [['new@x.org']])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_unticked_creates_the_invitation_and_shows_the_link_without_email(self):
        for name, url in self.send_urls():
            with self.subTest(name):
                self.reset()
                resp = self.client.post(url, follow=True)
                self.assertEqual(mail.outbox, [])
                self.inv.refresh_from_db()
                self.assertEqual(self.inv.status, InvitationStatus.SENT)
                self.assertNotEqual(self.inv.token, 'tok-old')
                text = self.all_text(resp)
                self.assertIn(f'/account/invite/{self.inv.token}/', text)
                self.assertIn('No email was sent', text)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_any_other_address_is_ignored(self):
        self.reset()
        self.client.post(self.send_urls()[0][1], {'recipients': ['evil@x.org']})
        self.assertEqual(mail.outbox, [])


class InvitationNonSuperuserTest(DeliveryBase):
    """A group Admin who is not a superuser: outside prod no invitation email is sent (ADR 0044)."""

    def setUp(self):
        super().setUp()
        self.admin_user = User.objects.create_user(username='gadmin', email='gadmin@x.com', password='p')
        GroupMembership.objects.create(user=self.admin_user, group=self.group, role=self.admin_role)
        self.client.force_login(self.admin_user)
        self.url = reverse('access_group_invite_send', args=[self.group.pk, self.inv.pk])

    def test_outside_prod_the_invitation_is_created_and_no_email_is_sent(self):
        for env in ('local', 'dev', 'stage'):
            with self.subTest(env), override_settings(PIPES_ENVIRONMENT=env):
                self.reset()
                resp = self.client.post(self.url, {'recipients': ['new@x.org']}, follow=True)
                self.assertEqual(mail.outbox, [])
                self.inv.refresh_from_db()
                self.assertEqual(self.inv.status, InvitationStatus.SENT)
                self.assertIn('No email was sent', self.all_text(resp))

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_emails_the_invitee(self):
        self.client.post(self.url)
        self.assertEqual([m.to for m in mail.outbox], [['new@x.org']])


class InvitationPageWiringTest(DeliveryBase):
    def test_superuser_list_page_has_modal_script_and_a_send_button_that_previews_through_csrf(self):
        import re
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.su)
        html = client.get(reverse('access_invitation_list')).content.decode()
        self.assertIn('id="email-preview-modal"', html)
        self.assertIn('email-preview.js', html)
        self.assertIn('data-ep-self', html)
        form = re.search(r'<form[^>]*action="[^"]*invitations/%d/send/"[^>]*>(.*?)</form>' % self.inv.pk, html, re.S).group(1)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', form).group(1)
        resp = client.post(reverse('access_invitation_send', args=[self.inv.pk]),
                           {'csrfmiddlewaretoken': token, 'preview': '1'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('new@x.org', resp.content.decode())

    def test_group_page_and_manage_page_have_the_modal(self):
        self.assertIn('id="email-preview-modal"',
                      self.client.get(reverse('access_group_detail', args=[self.group.pk])).content.decode())
        self.assertIn('id="email-preview-modal"',
                      self.client.get(reverse('catalog_detail', args=[self.catalog.pk])).content.decode())
