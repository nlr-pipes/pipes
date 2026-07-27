import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic.edit import FormView

from pipes.accounts.forms import CognitoPasswordChangeForm


class CognitoPasswordChangeView(LoginRequiredMixin, FormView):
    template_name = "password-change.html"
    form_class = CognitoPasswordChangeForm
    success_url = reverse_lazy("account_password_change")

    def form_valid(self, form):
        access_token = self.request.session.get("_cognito_access_token")
        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            client.change_password(
                AccessToken=access_token,
                PreviousPassword=form.cleaned_data["old_password"],
                ProposedPassword=form.cleaned_data["new_password1"],
            )
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code == "NotAuthorizedException":
                form.add_error(
                    "old_password",
                    "Incorrect password, or your session has expired — please log out and log in again.",
                )
            else:
                form.add_error(None, "An error occurred. Please try again.")
            return self.form_invalid(form)

        messages.success(self.request, "Your password has been updated successfully.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
