import hashlib
import logging

import boto3
from django.conf import settings
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from pipes.access.helpers.invitations import apply_invitations_for_user

from .models import APIKeyModel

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
            apply_invitations_for_user(user)
            logger.info("User %s auto-provisioned and logged in via CognitoAuthBackend", username)
        else:
            logger.info("User %s logged in via CognitoAuthBackend", user.email)

        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None


class APIKeyAuthentication(BaseAuthentication):
    # Accept both 'Token' (CLI) and 'Bearer' (Swagger UI / OpenAPI clients)
    _keywords = {'token', 'bearer'}

    def authenticate(self, request):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        if len(auth) != 2 or auth[0].lower() not in self._keywords:
            return None
        return self._authenticate_key(auth[1])

    def authenticate_header(self, request):
        return 'Bearer'

    def _authenticate_key(self, raw_key):
        if not raw_key.startswith('psk-'):
            raise AuthenticationFailed('Invalid API key.')
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        try:
            api_key = APIKeyModel.objects.select_related('user').get(key_hash=key_hash)
        except APIKeyModel.DoesNotExist:
            raise AuthenticationFailed('Invalid API key.')
        APIKeyModel.objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        return (api_key.user, api_key)
