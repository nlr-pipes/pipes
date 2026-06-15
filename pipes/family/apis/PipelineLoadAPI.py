from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class PipelineLoadAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, project_pk):
        project = get_object_or_404(Entity, pk=project_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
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

        # First visit — assemble from domain tables
        all_entities = list(downstream(project)) + [project]
        entity_ids = [e.pk for e in all_entities]

        versions = {
            v.entity_id: v
            for v in EntityVersion.objects.filter(
                entity_id__in=entity_ids, is_current=True
            ).select_related('entity')
        }

        relationships = EntityRelationship.objects.filter(
            source_id__in=entity_ids,
            target_id__in=entity_ids,
        ).exclude(label__startswith='_').values('id', 'source_id', 'target_id', 'label')

        nodes = [
            {
                'id': str(entity_id),
                'type': v.entity.kind,
                'position': {'x': 0, 'y': 0},
                'data': {**v.metadata, '_kind_label': v.entity.kind.replace('_', ' ').title()},
            }
            for entity_id, v in versions.items()
        ]

        edges = [
            {
                'id': str(r['id']),
                'source': str(r['source_id']),
                'target': str(r['target_id']),
                'label': r['label'],
            }
            for r in relationships
        ]

        return Response({
            'diagram_id': diagram.pk,
            'has_data': False,
            'nodes': nodes,
            'edges': edges,
        })
