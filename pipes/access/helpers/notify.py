"""Invitation email sender (see ADR 0027, AccessInvitation plan — Task 3).

`send_invitation_email` is the pure sender invoked by the invitation helpers
(`pipes.access.helpers.invitations`) once an `AccessInvitation` is ready to
be (re)sent. Wrapped in try/except, never raises; returns True only on an
actual successful send, following `public_approval_email.py`'s pattern.
"""
import logging

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


def send_invitation_email(request, invitation) -> bool:
    """Build the invite URL, render the subject/body templates, and send the
    invitation email. Never includes role in the template context. Returns
    False (never raises) on any failure."""
    try:
        invite_url = request.build_absolute_uri(
            reverse('account_invite_landing', kwargs={'token': invitation.token})
        )
        context = {
            'invitation': invitation,
            'invite_url': invite_url,
            'group_name': invitation.group.name if invitation.group else None,
            'inviter_name': (
                (invitation.invited_by.get_full_name() or invitation.invited_by.email)
                if invitation.invited_by else 'A PIPES admin'
            ),
        }
        subject = render_to_string('access-invitation-email-subject.txt', context).strip()
        body = render_to_string('access-invitation-email-body.txt', context)

        send_mail(
            subject,
            body,
            None,
            [invitation.email],
        )
        return True
    except Exception:
        logger.exception(
            'Failed to send invitation email (invitation=%s, email=%s)',
            invitation.pk, invitation.email,
        )
        return False
