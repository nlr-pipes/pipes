from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectTeamDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        team = get_object_or_404(
            downstream(project).filter(kind='team'),
            pk=kwargs['team_pk'],
        )

        meta = team.current_version.metadata if team.current_version else {}

        affiliated_models = Entity.objects.filter(
            incoming_relationships__source=team,
            incoming_relationships__label='affiliated',
        )

        return render(request, 'project/project-team-detail.html', {
            'entity': project,
            'family': project.family,
            'kind': project.kind,
            'list_url': reverse('project_list'),
            'team_entity': team,
            'team_meta': meta,
            'affiliated_models': affiliated_models,
        })
