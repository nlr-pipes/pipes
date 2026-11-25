from django.contrib import messages
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views import View

from pipes.access.helpers.invitations import apply_invitations_for_user
from pipes.accounts.tokens import account_activation_token


class ActivateView(View):
    def get(self, request, uidb64, token):
        user = self._get_user(uidb64)
        if user is None:
            return render(request, "activation-invalid.html")

        if user.is_active:
            messages.info(request, "Your account is already active. Please log in.")
            return redirect("account_login")

        if not account_activation_token.check_token(user, token):
            return render(request, "activation-invalid.html")

        user.is_active = True
        user.save()
        apply_invitations_for_user(user)
        messages.success(request, "Your account has been activated. You can now log in.")
        return redirect("account_login")

    def _get_user(self, uidb64):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            return User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return None
