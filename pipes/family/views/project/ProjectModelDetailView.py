from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectModelDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        meta = model.current_version.metadata if model.current_version else {}

        affiliated_team = (
            downstream(project)
            .filter(
                kind='team',
                outgoing_relationships__target=model,
                outgoing_relationships__label='affiliated',
            )
            .first()
        )

        return render(request, 'project/project-model-detail.html', {
            'entity': project,
            'family': project.family,
            'kind': project.kind,
            'list_url': reverse('project_list'),
            'model_entity': model,
            'model_meta': meta,
            'affiliated_team': affiliated_team,
        })
