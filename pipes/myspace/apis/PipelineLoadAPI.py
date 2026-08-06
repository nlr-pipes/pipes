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


class PipelineLoadAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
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

        # Always build from live domain data so new entities are never missing.
        # Preserve stored positions for nodes that were previously laid out.
        stored = diagram.data or {}
        stored_positions = {
            n['id']: n['position']
            for n in stored.get('nodes', [])
            if 'position' in n
        }
        stored_viewport = stored.get('viewport')
        has_data = bool(stored)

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
                'position': stored_positions.get(str(entity_id), {'x': 0, 'y': 0}),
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

        # has_data tells the frontend whether to run ELK layout (False) or
        # trust existing positions (True). Use True only when all current nodes
        # have stored positions — i.e. no new nodes were added since last save.
        current_ids = {str(eid) for eid in versions}
        all_positioned = current_ids.issubset(stored_positions.keys())

        response = {
            'diagram_id': diagram.pk,
            'has_data': has_data and all_positioned,
            'nodes': nodes,
            'edges': edges,
        }
        if stored_viewport:
            response['viewport'] = stored_viewport

        return Response(response)
