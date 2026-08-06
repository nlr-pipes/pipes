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


class ProjectRunSaveAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, run_pk):
        run = get_object_or_404(Entity, pk=run_pk, kind='project_run')

        project = Entity.objects.filter(
            outgoing_relationships__target=run,
            outgoing_relationships__label='runs',
            kind='project',
        ).first()
        if not project:
            return Response({'error': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=2):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=request.user,
            )

        diagram.data = request.data
        diagram.updated_by = request.user
        diagram.save(update_fields=['data', 'updated_by'])

        return Response({'diagram_id': diagram.pk})
