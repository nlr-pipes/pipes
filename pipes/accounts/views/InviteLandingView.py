from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.helpers.invitations import effective_status
from pipes.access.models import AccessInvitation
from pipes.accounts.views.internal.RegisterView import send_activation_email

_INVITE_PREFILL_KEY = "_invite_prefill"

_INVALID_STATUSES = (
    AccessInvitation.EXPIRED,
    AccessInvitation.REVOKED,
    AccessInvitation.ACCEPTED,
)


class InviteLandingView(View):
    """Landing page for an invitation link (`/account/invite/<token>/`).

    Resolves the token into one of three outcomes:
    - unknown/expired/revoked/accepted invitation -> invalid-link page
    - invitation email matches an active user -> "already registered" page
    - invitation email matches an inactive user -> resend-activation page
    - no matching user -> redirect to registration with session prefill
    """

    def _resolve_invitation(self, token):
        return AccessInvitation.objects.filter(token=token).first()

    def get(self, request, token, *args, **kwargs):
        invitation = self._resolve_invitation(token)
        if invitation is None or effective_status(invitation) in _INVALID_STATUSES:
            return render(request, "activation-invalid.html")

        existing_user = User.objects.filter(email__iexact=invitation.email).first()
        if existing_user is not None and existing_user.is_active:
            return render(request, "invite-already-registered.html")

        if existing_user is not None:
            return render(request, "invite-resend-activation.html", {"invited_user": existing_user})

        request.session[_INVITE_PREFILL_KEY] = {
            "email": invitation.email,
            "first_name": invitation.first_name,
            "last_name": invitation.last_name,
            "organization": invitation.organization,
        }
        return redirect(reverse("account_register"))

    def post(self, request, token, *args, **kwargs):
        invitation = self._resolve_invitation(token)
        if invitation is None or effective_status(invitation) in _INVALID_STATUSES:
            return render(request, "activation-invalid.html")

        existing_user = User.objects.filter(email__iexact=invitation.email).first()
        if existing_user is not None and existing_user.is_active:
            return render(request, "invite-already-registered.html")

        if existing_user is not None:
            send_activation_email(request, existing_user)
            return render(
                request,
                "invite-resend-activation.html",
                {"invited_user": existing_user, "sent": True},
            )

        request.session[_INVITE_PREFILL_KEY] = {
            "email": invitation.email,
            "first_name": invitation.first_name,
            "last_name": invitation.last_name,
            "organization": invitation.organization,
        }
        return redirect(reverse("account_register"))
