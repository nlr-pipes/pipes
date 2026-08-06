from rest_framework.authentication import SessionAuthentication

from pipes.accounts.authentication import APIKeyAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity


class ImpactAnalyzeAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(
            request.user, entity, min_level=3
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        proposed_changes = request.data.get('proposed_changes')
        if not isinstance(proposed_changes, dict):
            return Response(
                {'error': "'proposed_changes' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan = ImpactAnalyzer(entity, proposed_changes).analyze()
        return Response(plan.to_dict())
