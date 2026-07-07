from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity


class ImpactApplyAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(
            request.user, entity, min_level=3
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        proposed_metadata = request.data.get('metadata')
        if not isinstance(proposed_metadata, dict):
            return Response(
                {'error': "'metadata' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        current_meta = entity.current_version.metadata
        proposed_changes = {
            k: v for k, v in proposed_metadata.items()
            if current_meta.get(k) != v
        }

        # Server-side guard: re-run impact analysis
        plan = ImpactAnalyzer(entity, proposed_changes).analyze()
        if not plan.can_apply:
            return Response(plan.to_dict(), status=status.HTTP_409_CONFLICT)

        version = entity.current_version
        version.metadata = proposed_metadata
        version.save(update_fields=['metadata'])

        new_name = proposed_metadata.get('name')
        if new_name and new_name != entity.name:
            entity.name = new_name
            entity.save(update_fields=['name'])

        return Response({
            'entity_id':   entity.pk,
            'entity_name': entity.name,
            'metadata':    version.metadata,
        })
