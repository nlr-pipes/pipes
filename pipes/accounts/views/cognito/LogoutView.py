import boto3
from django.conf import settings

from pipes.accounts.views.internal.LogoutView import LogoutView


class CognitoLogoutView(LogoutView):
    def dispatch(self, request, *args, **kwargs):
        access_token = request.session.get("_cognito_access_token")
        if access_token:
            client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
            try:
                client.global_sign_out(AccessToken=access_token)
            except Exception:
                pass
        return super().dispatch(request, *args, **kwargs)
