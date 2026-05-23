from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.configs.models import ConfigRecord
from pipes.configs.parser import parse_config_content
from pipes.domain.models import Entity, EntityVersion
from pipes.registry.loader import get_validator_class


class ConfigSubmitAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = (request.data.get('content') or '').strip()
        fmt = (request.data.get('format') or '').strip().upper()
        name = (request.data.get('name') or '').strip()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)
        if not name:
            return Response({'errors': ["'name' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        ValidatorClass = get_validator_class('default')
        validator = ValidatorClass(data)
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        if validator.is_append_mode:
            return Response(
                {'errors': ['Append mode (project_id) is not yet implemented.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if validator.is_catalog:
            return Response(
                {'errors': ['Catalog origin is not yet implemented.']},
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )

        try:
            with transaction.atomic():
                config_record = ConfigRecord.objects.create(
                    name=name,
                    data=content,
                    format=fmt,
                    status=ConfigRecord.Status.SUBMITTED,
                    created_by=request.user,
                    updated_by=request.user,
                )
                entity = Entity.objects.create(
                    family=config_record.family,
                    kind='project',
                    name=validator.project.name,
                    created_by=request.user,
                )
                EntityVersion.objects.create(
                    entity=entity,
                    version=1,
                    schema_version='v1',
                    metadata=validator.project.model_dump(mode='json'),
                    is_current=True,
                    created_by=request.user,
                )
                config_record.entities.add(entity)
                return Response({'id': config_record.pk, 'entity_id': entity.pk}, status=status.HTTP_201_CREATED)

        except Exception:
            return Response(
                {'errors': ['An unexpected error occurred. Please try again.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
