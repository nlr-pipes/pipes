"""Access invitation email (ADR 0027, ADR 0042).

`send_invitation_email` is the sender invoked by the invitation views once an
`AccessInvitation` has been marked sent (`pipes.access.helpers.invitations`).
The role is never part of the template context.
"""
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.notification.helpers.shared.sender import fail_safe


@fail_safe(lambda request, invitation: f'invitation email (invitation={invitation.pk}, email={invitation.email})')
def send_invitation_email(request, invitation) -> bool:
    """Build the invite URL, render the subject/body templates and send the
    invitation email. Returns False (never raises, via `fail_safe`) on failure."""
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
    subject = render_to_string('notification/invitation/access-invitation-subject.txt', context).strip()
    body = render_to_string('notification/invitation/access-invitation-body.txt', context)
    send_mail(subject, body, None, [invitation.email])
    return True
