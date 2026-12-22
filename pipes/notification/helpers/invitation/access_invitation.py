"""Access invitation email (ADR 0027, ADR 0042, ADR 0044).

`build_invitation_plan` builds the one message of an `AccessInvitation`; the invitation views send it
through `plan.send_plans` once the invitation has been marked sent (`pipes.access.helpers.invitations`).
The role is never part of the template context.
"""
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup


def build_invitation_plan(request, invitation, *, invite_url=None) -> EmailPlan | None:
    """The invitation email: To the invitee, who is always emailed in every environment (the user typed
    the address on purpose, so the dev and stage rule for stored addresses does not apply, ADR 0044).

    `invite_url` overrides the link; the preview passes a placeholder because the token is only
    made when the invitation is sent. None when the invitation has no usable address."""
    invitee = unique_addresses([invitation.email])
    if not invitee:
        return None
    if invite_url is None:
        invite_url = request.build_absolute_uri(
            reverse('account_invite_landing', kwargs={'token': invitation.token}))
    context = {
        'invitation': invitation,
        'invite_url': invite_url,
        'group_name': invitation.group.name if invitation.group else None,
        'inviter_name': (
            (invitation.invited_by.get_full_name() or invitation.invited_by.email)
            if invitation.invited_by else 'A PIPES admin'
        ),
    }
    subject = ' '.join(render_to_string('notification/invitation/access-invitation-subject.txt', context).split())
    body = render_to_string('notification/invitation/access-invitation-body.txt', context)
    return EmailPlan('invitation', subject, body, html=False, unrestricted=True,
                     to=[RecipientGroup('invitee', invitation.email, invitee, default_ticked=True)])
