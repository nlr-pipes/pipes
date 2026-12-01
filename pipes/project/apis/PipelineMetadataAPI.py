from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.auth import APIKeyAuthentication

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.stage import COMPLETE, entity_stage
from pipes.domain.models import Entity
from pipes.family.utils import get_kind_label


class PipelineMetadataAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=3):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        version = entity.versions.filter(is_current=True).first()
        if not version:
            return Response({'error': 'No current version found.'}, status=status.HTTP_404_NOT_FOUND)

        if entity_stage(entity) == COMPLETE:
            label = get_kind_label(entity.family, entity.kind)
            return Response(
                {'error': f'This {label} is Complete and cannot be changed here. Reopen it first.'},
                status=status.HTTP_409_CONFLICT,
            )

        metadata = request.data.get('metadata')
        if metadata is None:
            return Response({'errors': ["'metadata' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        version.metadata = metadata
        version.save(update_fields=['metadata'])

        return Response({'metadata': version.metadata})
