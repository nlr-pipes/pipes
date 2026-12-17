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
    invitation.expires_at = invitation.sent_at + timedelta(days=14)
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
