from django.contrib.auth.models import User
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.helpers.invitations import effective_status
from pipes.access.models import AccessInvitation, InvitationStatus
from pipes.accounts.views.internal.RegisterView import send_activation_email

_INVITE_PREFILL_KEY = "_invite_prefill"

_INVALID_STATUSES = (
    InvitationStatus.EXPIRED,
    InvitationStatus.REVOKED,
    InvitationStatus.ACCEPTED,
)


class InviteLandingView(View):
    """Landing page for an invitation link (`/account/invite/<token>/`).

    Resolves the token into one of three outcomes:
    - unknown/expired/revoked/accepted invitation -> invalid-link page
    - invitation email matches an active user -> "already registered" page
    - invitation email matches an inactive user -> resend-activation page
    - no matching user -> redirect to registration with session prefill
    """

    def _resolve(self, request, token):
        """Resolve `token` against invitations and users.

        Returns either a finished `HttpResponse` (invalid link, already-registered,
        or the no-user prefill-and-redirect case), or the existing **inactive**
        `User` row when the resend-activation case applies — letting `get`/`post`
        each decide how to handle that one case differently.
        """
        invitation = AccessInvitation.objects.filter(token=token).first()
        if invitation is None or effective_status(invitation) in _INVALID_STATUSES:
            return render(request, "activation-invalid.html")

        existing_user = User.objects.filter(email__iexact=invitation.email).first()
        if existing_user is not None and existing_user.is_active:
            return render(request, "invite-already-registered.html")

        if existing_user is not None:
            return existing_user

        request.session[_INVITE_PREFILL_KEY] = {
            "email": invitation.email,
            "first_name": invitation.first_name,
            "last_name": invitation.last_name,
            "organization": invitation.organization,
        }
        return redirect(reverse("account_register"))

    def get(self, request, token, *args, **kwargs):
        result = self._resolve(request, token)
        if isinstance(result, HttpResponse):
            return result

        existing_user = result
        return render(request, "invite-resend-activation.html", {"invited_user": existing_user})

    def post(self, request, token, *args, **kwargs):
        result = self._resolve(request, token)
        if isinstance(result, HttpResponse):
            return result

        existing_user = result
        send_activation_email(request, existing_user)
        return render(
            request,
            "invite-resend-activation.html",
            {"invited_user": existing_user, "sent": True},
        )
