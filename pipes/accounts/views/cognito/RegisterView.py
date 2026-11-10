import logging

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.urls import reverse_lazy
from django.views.generic.edit import FormView

from pipes.accounts.forms import RegistrationForm

logger = logging.getLogger(__name__)

_PENDING_KEY = "_cognito_pending_registration"
_INVITE_PREFILL_KEY = "_invite_prefill"


class CognitoRegisterView(FormView):
    template_name = "register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("account_register_confirm")

    def get_initial(self):
        initial = super().get_initial()
        prefill = self.request.session.get(_INVITE_PREFILL_KEY)
        if prefill:
            initial.update(
                {
                    "email": prefill.get("email", ""),
                    "first_name": prefill.get("first_name", ""),
                    "last_name": prefill.get("last_name", ""),
                    "organization": prefill.get("organization", ""),
                }
            )
        return initial

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        password = form.cleaned_data["password1"]
        first_name = form.cleaned_data["first_name"]
        last_name = form.cleaned_data["last_name"]
        org_name = form.cleaned_data["organization"]

        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            response = client.sign_up(
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
                Username=email,
                Password=password,
                UserAttributes=[
                    {"Name": "email", "Value": email},
                    {"Name": "given_name", "Value": first_name},
                    {"Name": "family_name", "Value": last_name},
                    {"Name": "custom:organization", "Value": org_name},
                ],
            )
            logger.info(
                "Cognito sign_up response for %s: UserConfirmed=%s CodeDelivery=%s",
                email,
                response.get("UserConfirmed"),
                response.get("CodeDeliveryDetails"),
            )
        except ClientError as e:
            code = e.response["Error"]["Code"]
            logger.error(
                "Cognito sign_up error for %s: %s %s",
                email, code, e.response["Error"].get("Message", ""),
            )
            if code == "UsernameExistsException":
                form.add_error("email", "This email is already registered.")
            else:
                form.add_error(None, e.response["Error"].get("Message", "Registration failed. Please try again."))
            return self.form_invalid(form)
        except Exception:
            logger.exception("Unexpected error during Cognito sign_up for %s", email)
            form.add_error(None, "An unexpected error occurred. Please try again.")
            return self.form_invalid(form)

        self.request.session[_PENDING_KEY] = {
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "organization": org_name,
        }
        self.request.session.pop(_INVITE_PREFILL_KEY, None)
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        context["invite_prefill_active"] = bool(self.request.session.get(_INVITE_PREFILL_KEY))
        return context
