from rest_framework.authentication import SessionAuthentication

from pipes.accounts.authentication import APIKeyAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class ProjectRunLoadAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, run_pk):
        run = get_object_or_404(Entity, pk=run_pk, kind='project_run')

        project = Entity.objects.filter(
            outgoing_relationships__target=run,
            outgoing_relationships__label='runs',
            kind='project',
        ).first()
        if not project:
            return Response({'error': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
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

        has_data = bool(diagram.data)

        if has_data:
            stored = diagram.data
            public_edges = [e for e in stored.get('edges', []) if not e.get('label', '').startswith('_')]
            return Response({
                'diagram_id': diagram.pk,
                'has_data': True,
                **stored,
                'edges': public_edges,
            })

        # First visit — assemble model nodes and handoff edges
        model_entities = list(downstream(run).filter(kind='model'))
        model_ids = [m.pk for m in model_entities]

        versions = {
            v.entity_id: v
            for v in EntityVersion.objects.filter(
                entity_id__in=model_ids, is_current=True
            ).select_related('entity')
        }

        handoff_rels = EntityRelationship.objects.filter(
            source_id__in=model_ids,
            target_id__in=model_ids,
            label='handoff',
        ).values('id', 'source_id', 'target_id', 'label', 'metadata')

        nodes = [
            {
                'id': str(entity_id),
                'type': 'model',
                'position': {'x': 0, 'y': 0},
                'data': {**v.metadata, '_kind_label': 'Model'},
            }
            for entity_id, v in versions.items()
        ]

        edges = [
            {
                'id': str(r['id']),
                'source': str(r['source_id']),
                'target': str(r['target_id']),
                'label': r['label'],
                'data': r['metadata'],
            }
            for r in handoff_rels
        ]

        return Response({
            'diagram_id': diagram.pk,
            'has_data': False,
            'nodes': nodes,
            'edges': edges,
        })
