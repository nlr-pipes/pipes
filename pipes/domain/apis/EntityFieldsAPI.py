from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.auth import APIKeyAuthentication
from pipes.domain.helpers.entity_form import build_entity_form_fields, fields_to_dicts
from pipes.domain.helpers.entity_update import schema_class_for, supports_update, user_can_update
from pipes.domain.helpers.stage import stage_context
from pipes.domain.models import Entity
from pipes.family.utils import get_kind_label


class EntityFieldsAPI(APIView):
    """The schema-driven field descriptors of an entity's current metadata, for the pipeline panel."""

    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        entity = get_object_or_404(Entity, pk=pk)
        if not supports_update(entity):
            return Response({'error': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        version = entity.current_version
        if version is None:
            return Response({'error': 'No current version found.'}, status=status.HTTP_404_NOT_FOUND)

        if not user_can_update(request.user, entity, min_level=1):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        metadata = version.metadata or {}
        fields = build_entity_form_fields(metadata, schema_class_for(entity))
        return Response({
            'entity_id': entity.pk,
            'kind': entity.kind,
            'kind_label': get_kind_label(entity.family, entity.kind),
            'name': metadata.get('name') or entity.name,
            'can_edit': user_can_update(request.user, entity, min_level=3),
            **stage_context(entity),
            'fields': fields_to_dicts(fields),
        })
