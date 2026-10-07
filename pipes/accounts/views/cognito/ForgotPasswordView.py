import logging

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.urls import reverse_lazy
from django.views.generic.edit import FormView

from pipes.accounts.forms import CognitoForgotPasswordForm

logger = logging.getLogger(__name__)

RESET_EMAIL_KEY = "_cognito_password_reset_email"


class CognitoForgotPasswordView(FormView):
    template_name = "password-reset.html"
    form_class = CognitoForgotPasswordForm
    success_url = reverse_lazy("account_password_reset_verify")

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            client.forgot_password(
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                Username=email,
            )
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code == "UserNotFoundException":
                logger.info("Cognito forgot_password requested for unknown email %s", email)
            else:
                logger.error(
                    "Cognito forgot_password error for %s: %s %s",
                    email, code, e.response["Error"].get("Message", ""),
                )
        except Exception:
            logger.exception("Unexpected error during Cognito forgot_password for %s", email)

        self.request.session[RESET_EMAIL_KEY] = email
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context
