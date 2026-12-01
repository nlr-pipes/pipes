from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.auth import APIKeyAuthentication

from django.shortcuts import get_object_or_404

from pipes.domain.models import Entity
from pipes.domain.helpers.entity_update import plan_changes, user_can_update


class ImpactAnalyzeAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not user_can_update(request.user, entity):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        proposed_changes = request.data.get('proposed_changes')
        if not isinstance(proposed_changes, dict):
            return Response(
                {'error': "'proposed_changes' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan = plan_changes(entity, proposed_changes)
        return Response(plan.to_dict())
