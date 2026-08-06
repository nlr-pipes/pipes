from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.accounts.authentication import APIKeyAuthentication

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class PipelineSaveAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, project_pk):
        project = get_object_or_404(Entity, pk=project_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=2):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = project.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{project.name} — Pipeline",
                family=project.family,
                anchor=project,
                view='pipeline',
                created_by=request.user,
            )

        diagram.data = request.data
        diagram.updated_by = request.user
        diagram.save(update_fields=['data', 'updated_by'])

        return Response({'diagram_id': diagram.pk})
