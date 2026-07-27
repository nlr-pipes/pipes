import boto3
from botocore.exceptions import ClientError

from pipes.accounts.views.LogoutView import LogoutView


class CognitoLogoutView(LogoutView):
    def dispatch(self, request, *args, **kwargs):
        access_token = request.session.get("_cognito_access_token")
        if access_token:
            client = boto3.client("cognito-idp")
            try:
                client.global_sign_out(AccessToken=access_token)
            except ClientError:
                pass
        return super().dispatch(request, *args, **kwargs)
