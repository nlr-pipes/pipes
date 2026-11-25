import logging

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic.edit import FormView

from pipes.access.helpers.invitations import apply_invitations_for_user
from pipes.accounts.forms import CognitoConfirmationCodeForm
from pipes.accounts.models import Organization, UserProfile

logger = logging.getLogger(__name__)

_PENDING_KEY = "_cognito_pending_registration"


class CognitoRegisterConfirmView(FormView):
    template_name = "cognito-register-confirm.html"
    form_class = CognitoConfirmationCodeForm
    success_url = reverse_lazy("account_login")

    def dispatch(self, request, *args, **kwargs):
        if _PENDING_KEY not in request.session:
            return redirect(reverse("account_register"))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        pending = self.request.session.get(_PENDING_KEY, {})
        context["pending_email"] = pending.get("email", "")
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context

    def form_valid(self, form):
        pending = self.request.session[_PENDING_KEY]
        email = pending["email"]
        code = form.cleaned_data["code"]

        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            client.confirm_sign_up(
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                Username=email,
                ConfirmationCode=code,
            )
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            logger.error(
                "Cognito confirm_sign_up error for %s: %s %s",
                email, error_code, e.response["Error"].get("Message", ""),
            )
            if error_code in ("CodeMismatchException", "ExpiredCodeException"):
                form.add_error("code", e.response["Error"].get("Message", "Invalid or expired code."))
            else:
                form.add_error(None, e.response["Error"].get("Message", "Confirmation failed. Please try again."))
            return self.form_invalid(form)
        except Exception:
            logger.exception("Unexpected error during confirm_sign_up for %s", email)
            form.add_error(None, "An unexpected error occurred. Please try again.")
            return self.form_invalid(form)

        attributes = self._fetch_cognito_attributes(client, email, pending)

        with transaction.atomic():
            user = User.objects.create_user(
                username=email,
                email=email,
                first_name=attributes["first_name"],
                last_name=attributes["last_name"],
                is_active=True,
            )
            user.set_unusable_password()
            user.save()
            org_name = attributes["organization"]
            org, _ = Organization.objects.get_or_create(
                name__iexact=org_name,
                defaults={"name": org_name},
            )
            UserProfile.objects.create(user=user, organization=org)

        apply_invitations_for_user(user)

        del self.request.session[_PENDING_KEY]
        logger.info("User %s confirmed and provisioned via CognitoRegisterConfirmView", email)
        messages.success(self.request, "Your email has been verified. You can now log in.")
        return super().form_valid(form)

    def _fetch_cognito_attributes(self, client, email, pending):
        """Retrieve the authoritative given_name/family_name/organization attributes
        from Cognito itself rather than trusting the session copy, falling back to the
        session values only if the Cognito lookup is unavailable."""
        try:
            response = client.admin_get_user(
                UserPoolId=settings.AWS_COGNITO_USER_POOL_ID,
                Username=email,
            )
        except Exception:
            logger.exception("admin_get_user failed for %s; falling back to session data", email)
            return pending

        cognito_attrs = {
            attr["Name"]: attr["Value"] for attr in response.get("UserAttributes", [])
        }
        return {
            "first_name": cognito_attrs.get("given_name") or pending["first_name"],
            "last_name": cognito_attrs.get("family_name") or pending["last_name"],
            "organization": cognito_attrs.get("custom:organization") or pending["organization"],
        }

    def post(self, request, *args, **kwargs):
        if "resend" in request.POST:
            return self._resend_code(request)
        return super().post(request, *args, **kwargs)

    def _resend_code(self, request):
        pending = request.session.get(_PENDING_KEY, {})
        email = pending.get("email", "")
        if email:
            client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
            try:
                client.resend_confirmation_code(
                    ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                    Username=email,
                )
                logger.info("Resent confirmation code for %s", email)
            except Exception:
                logger.exception("Failed to resend confirmation code for %s", email)
        return redirect(reverse("account_register_confirm"))
