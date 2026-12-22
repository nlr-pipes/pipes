import secrets
from datetime import timedelta

from django.contrib.auth.models import User
from django.utils import timezone

from pipes.access.models import AccessInvitation, GroupMembership, InvitationStatus


def create_or_update_invitation(email, *, group=None, role=None, invited_by, first_name='', last_name='', organization=''):
    """Create a new pending invitation, or update a matching in-flight one in place.

    Returns `(invitation, None)` on success or `(None, error_string)` on failure.
    """
    email = email.lower().strip()

    if User.objects.filter(email__iexact=email, is_active=True).exists():
        return None, f'A user with email {email} already has an account.'

    if group is not None and role is None:
        return None, 'A role must be selected when inviting to a group.'

    existing = AccessInvitation.objects.filter(
        email__iexact=email, group=group, status__in=[InvitationStatus.PENDING, InvitationStatus.SENT],
    ).first()

    if existing:
        existing.role = role
        existing.first_name = first_name
        existing.last_name = last_name
        existing.organization = organization
        existing.save()
        return existing, None

    invitation = AccessInvitation.objects.create(
        email=email,
        group=group,
        role=role,
        first_name=first_name,
        last_name=last_name,
        organization=organization,
        invited_by=invited_by,
        token=secrets.token_urlsafe(32),
        status=InvitationStatus.PENDING,
    )
    return invitation, None


INVITATION_VALID_DAYS = 14


def effective_status(invitation):
    """Return the invitation's status, lazily resolving SENT -> EXPIRED past expiry."""
    if invitation.status == InvitationStatus.SENT and invitation.expires_at and invitation.expires_at < timezone.now():
        return InvitationStatus.EXPIRED
    return invitation.status


def mark_invitation_sent(invitation):
    """Mark `invitation` as sent: new token, fresh clock, SENT status. Does not send email.

    Returns an error string, or None on success.
    """
    if effective_status(invitation) not in (InvitationStatus.PENDING, InvitationStatus.SENT, InvitationStatus.EXPIRED):
        return 'This invitation can no longer be sent.'
    invitation.token = secrets.token_urlsafe(32)
    invitation.sent_at = timezone.now()
    invitation.expires_at = invitation.sent_at + timedelta(days=INVITATION_VALID_DAYS)
    invitation.status = InvitationStatus.SENT
    invitation.save()
    return None


def revoke_invitation(invitation):
    """Mark `invitation` as revoked. Returns an error string, or None on success."""
    if effective_status(invitation) not in (InvitationStatus.PENDING, InvitationStatus.SENT):
        return 'This invitation can no longer be revoked.'
    invitation.status = InvitationStatus.REVOKED
    invitation.save()
    return None


def update_invitation(invitation, *, group=None, role=None):
    """Edit `group`/`role` on an in-flight invitation. Returns an error string, or None."""
    if effective_status(invitation) not in (InvitationStatus.PENDING, InvitationStatus.SENT):
        return 'This invitation can no longer be edited.'
    if group is not None and role is None:
        return 'A role must be selected when inviting to a group.'
    invitation.group = group
    invitation.role = role
    invitation.save()
    return None


def apply_invitations_for_user(user):
    """Apply every outstanding, non-expired invitation matching `user`'s email.

    For each matching invitation: if it names a group, ensure a GroupMembership exists
    (without clobbering an already-existing one); always mark the invitation ACCEPTED.
    """
    invitations = AccessInvitation.objects.filter(
        email__iexact=user.email, accepted_at__isnull=True,
    ).exclude(status=InvitationStatus.REVOKED)

    for invitation in invitations:
        if effective_status(invitation) == InvitationStatus.EXPIRED:
            continue
        if invitation.group_id:
            GroupMembership.objects.get_or_create(
                user=user, group=invitation.group, defaults={'role': invitation.role},
            )
        invitation.accepted_at = timezone.now()
        invitation.status = InvitationStatus.ACCEPTED
        invitation.save()


def preview_invitation(request, invitation):
    """Step 2 of the Send/Resend modal (ADR 0044): the invitation email as it would go out.

    Returns the rendered preview fragment, or None when the invitation can no longer be sent
    (the real action then reports why). Writes nothing: the token is only made on send, so the
    link is a placeholder."""
    from django.conf import settings
    from django.template.loader import render_to_string

    from pipes.notification.helpers.invitation.access_invitation import build_invitation_plan
    from pipes.notification.helpers.plan import recipient_mode, safe_build, ticked

    if effective_status(invitation) not in (InvitationStatus.PENDING, InvitationStatus.SENT, InvitationStatus.EXPIRED):
        return None
    plan = safe_build(build_invitation_plan, request, invitation,
                      invite_url='(the invitation link is created when you send)')
    if plan is None:
        return None
    mode = recipient_mode(request.user)
    return render_to_string('notification/invitation/_invitation_preview.html', {
        'invitation': invitation, 'plan': plan, 'group': plan.to[0], 'mode': mode,
        'group_ticked': ticked(plan.to[0], mode), 'resend': effective_status(invitation) != InvitationStatus.PENDING,
        'valid_days': INVITATION_VALID_DAYS, 'environment': settings.PIPES_ENVIRONMENT,
        'form_id': request.POST.get('_ep_form', '')}, request=request)


def deliver_invitation(request, invitation):
    """Mark `invitation` sent and email the invitee when the mode and the ticked boxes allow it.

    Returns `(error, notice)`: `error` is a string when the invitation could not be sent (or its
    email failed); `notice` is a success sentence for a sent invitation, naming who was emailed, or,
    when nobody was, giving the invite link to pass on by hand (ADR 0044)."""
    from django.urls import reverse

    from pipes.notification.helpers.invitation.access_invitation import build_invitation_plan
    from pipes.notification.helpers.plan import parse_selection, safe_build, send_plans

    error = mark_invitation_sent(invitation)
    if error:
        return error, None
    plan = safe_build(build_invitation_plan, request, invitation)
    emailed = send_plans([plan] if plan else [], parse_selection(request.POST), request.user)
    if emailed:
        return None, f'Invitation emailed to {", ".join(emailed)}.'
    link = request.build_absolute_uri(reverse('account_invite_landing', kwargs={'token': invitation.token}))
    if plan is not None and _chosen_nobody(plan, request):
        return None, f'Invitation created for {invitation.email}. No email was sent. Invite link: {link}'
    return 'Invitation created, but the email failed to send — try resending', None


def _chosen_nobody(plan, request):
    """True when the plan had a recipient but the mode and the ticks left nobody (not a send failure)."""
    from pipes.notification.helpers.plan import parse_selection, resolve
    to, cc = resolve(plan, parse_selection(request.POST), request.user)
    return not (to or cc)


def invitation_preview_response(request, invitation):
    """The preview as an HTTP response: 200 with the email, or 204 when there is nothing to review."""
    from django.http import HttpResponse

    html = preview_invitation(request, invitation)
    return HttpResponse(html) if html is not None else HttpResponse(status=204)
