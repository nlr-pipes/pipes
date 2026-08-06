from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.authentication import APIKeyAuthentication

from pipes.config.parser import parse_config_content
from pipes.family.utils import get_validator_class


class ConfigValidateAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = (request.data.get('content') or '').strip()
        fmt = (request.data.get('format') or '').strip().upper()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        family = (request.data.get('family') or 'default').strip()
        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind='project')
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        return Response({'message': 'Validation successful.'}, status=status.HTTP_200_OK)
