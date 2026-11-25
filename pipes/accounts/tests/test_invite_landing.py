from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessInvitation, InvitationStatus


class InviteLandingViewTest(TestCase):
    def test_unknown_token_shows_invalid(self):
        resp = self.client.get(reverse('account_invite_landing', args=['nope']))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'activation-invalid.html')

    def test_no_existing_user_redirects_to_register_with_prefill(self):
        AccessInvitation.objects.create(email='new@x.com', first_name='Jo', token='tok1')
        resp = self.client.get(reverse('account_invite_landing', args=['tok1']))
        self.assertRedirects(resp, reverse('account_register'))
        self.assertEqual(self.client.session['_invite_prefill']['email'], 'new@x.com')

    def test_active_user_shows_already_registered(self):
        User.objects.create_user(username='x', email='x@x.com', password='p', is_active=True)
        AccessInvitation.objects.create(email='x@x.com', token='tok2')
        resp = self.client.get(reverse('account_invite_landing', args=['tok2']))
        self.assertTemplateUsed(resp, 'invite-already-registered.html')

    def test_inactive_user_shows_resend_screen_and_resends_on_post(self):
        User.objects.create_user(username='y', email='y@x.com', password='p', is_active=False)
        AccessInvitation.objects.create(email='y@x.com', token='tok3')
        resp = self.client.get(reverse('account_invite_landing', args=['tok3']))
        self.assertTemplateUsed(resp, 'invite-resend-activation.html')
        resp2 = self.client.post(reverse('account_invite_landing', args=['tok3']))
        self.assertEqual(len(mail.outbox), 1)

    def test_revoked_invitation_shows_invalid(self):
        AccessInvitation.objects.create(email='z@x.com', token='tok4', status=InvitationStatus.REVOKED)
        resp = self.client.get(reverse('account_invite_landing', args=['tok4']))
        self.assertTemplateUsed(resp, 'activation-invalid.html')
