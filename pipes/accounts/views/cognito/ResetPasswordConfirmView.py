import logging

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic.edit import FormView

from pipes.accounts.forms import CognitoResetPasswordForm
from pipes.accounts.views.cognito.ForgotPasswordView import RESET_EMAIL_KEY

logger = logging.getLogger(__name__)


class CognitoResetPasswordConfirmView(FormView):
    template_name = "cognito-password-reset-confirm.html"
    form_class = CognitoResetPasswordForm
    success_url = reverse_lazy("account_login")

    def dispatch(self, request, *args, **kwargs):
        if RESET_EMAIL_KEY not in request.session:
            return redirect(reverse("account_password_reset"))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pending_email"] = self.request.session.get(RESET_EMAIL_KEY, "")
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context

    def form_valid(self, form):
        email = self.request.session[RESET_EMAIL_KEY]
        code = form.cleaned_data["code"]
        new_password = form.cleaned_data["new_password1"]

        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            client.confirm_forgot_password(
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                Username=email,
                ConfirmationCode=code,
                Password=new_password,
            )
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            logger.error(
                "Cognito confirm_forgot_password error for %s: %s %s",
                email, error_code, e.response["Error"].get("Message", ""),
            )
            if error_code in ("CodeMismatchException", "ExpiredCodeException"):
                form.add_error("code", e.response["Error"].get("Message", "Invalid or expired code."))
            elif error_code == "InvalidPasswordException":
                form.add_error(
                    "new_password1",
                    e.response["Error"].get("Message", "Password does not meet requirements."),
                )
            else:
                form.add_error(None, e.response["Error"].get("Message", "Password reset failed. Please try again."))
            return self.form_invalid(form)
        except Exception:
            logger.exception("Unexpected error during confirm_forgot_password for %s", email)
            form.add_error(None, "An unexpected error occurred. Please try again.")
            return self.form_invalid(form)

        del self.request.session[RESET_EMAIL_KEY]
        logger.info("Password reset completed via Cognito for %s", email)
        messages.success(self.request, "Your password has been reset. You can now log in.")
        return super().form_valid(form)

    def post(self, request, *args, **kwargs):
        if "resend" in request.POST:
            return self._resend_code(request)
        return super().post(request, *args, **kwargs)

    def _resend_code(self, request):
        email = request.session.get(RESET_EMAIL_KEY, "")
        if email:
            client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
            try:
                client.forgot_password(
                    ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                    Username=email,
                )
                logger.info("Resent password reset code for %s", email)
            except Exception:
                logger.exception("Failed to resend password reset code for %s", email)
        return redirect(reverse("account_password_reset_verify"))
