from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.auth import APIKeyAuthentication

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.project.helpers.entity_update import apply_update


class ImpactApplyAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(
            request.user, entity, min_level=3
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        if not entity.current_version:
            return Response({'error': 'No current version found.'}, status=status.HTTP_404_NOT_FOUND)

        proposed_metadata = request.data.get('metadata')
        if not isinstance(proposed_metadata, dict):
            return Response(
                {'error': "'metadata' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = apply_update(entity, proposed_metadata, request.user)
        if result.reason == 'no_version':
            return Response({'error': 'No current version found.'}, status=status.HTTP_404_NOT_FOUND)
        if result.reason == 'conflict':
            return Response(result.plan.to_dict(), status=status.HTTP_409_CONFLICT)
        if result.reason == 'invalid':
            return Response({'errors': result.errors}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        return Response({
            'entity_id':   entity.pk,
            'entity_name': entity.name,
            'metadata':    entity.current_version.metadata,
        })
