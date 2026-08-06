import hashlib

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import APIKeyModel


class APIKeyAuthentication(BaseAuthentication):
    keyword = 'Token'

    def authenticate(self, request):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        if len(auth) != 2 or auth[0].lower() != self.keyword.lower():
            return None
        return self._authenticate_key(auth[1])

    def authenticate_header(self, request):
        return 'Token realm="api"'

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
