from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream


class ProjectTeamListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        is_editor = request.user.is_superuser or user_has_role_on_object(
            request.user, entity, min_level=3
        )

        team_entities = list(
            downstream(entity)
            .filter(kind='team')
            .prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            )
        )

        # Bulk-fetch affiliated models for all teams — no N+1
        affiliated_rels = EntityRelationship.objects.filter(
            source__in=team_entities,
            label='affiliated',
        ).select_related('target')

        models_by_team = {}
        for rel in affiliated_rels:
            models_by_team.setdefault(rel.source_id, []).append(rel.target)

        teams = []
        for team in team_entities:
            meta = team.current_versions[0].metadata if team.current_versions else {}
            teams.append({
                'entity': team,
                'name': meta.get('name', team.name),
                'description': meta.get('description', ''),
                'member_count': len(meta.get('members', [])),
                'affiliated_models': models_by_team.get(team.pk, []),
            })

        teams.sort(key=lambda t: t['name'])

        return render(request, 'project-team-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'teams': teams,
            'is_editor': is_editor,
        })
