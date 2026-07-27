import logging

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib.auth.models import User

logger = logging.getLogger(__name__)


class InternalAuthBackend:
    def authenticate(self, request, username=None, password=None, **kwargs):
        try:
            user = User.objects.get(email__iexact=username)
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            return None
        if user.check_password(password) and user.is_active:
            logger.info("User %s logged in via InternalAuthBackend", user.email)
            return user
        return None

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None


class CognitoAuthBackend:
    def authenticate(self, request, username=None, password=None, **kwargs):
        client = boto3.client("cognito-idp", region_name=settings.AWS_COGNITO_REGION)
        try:
            response = client.initiate_auth(
                AuthFlow="USER_PASSWORD_AUTH",
                AuthParameters={
                    "USERNAME": username,
                    "PASSWORD": password,
                },
                ClientId=settings.AWS_COGNITO_APP_CLIENT_ID,
            )
        except Exception:
            return None

        auth_result = response.get("AuthenticationResult")
        if not auth_result:
            return None

        request.session["_cognito_access_token"] = auth_result["AccessToken"]

        try:
            user = User.objects.get(email__iexact=username)
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            user = User(username=username, email=username, is_active=True)
            user.set_unusable_password()
            user.save()
            logger.info("User %s auto-provisioned and logged in via CognitoAuthBackend", username)
        else:
            logger.info("User %s logged in via CognitoAuthBackend", user.email)

        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
