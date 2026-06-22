from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectModelRunDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        run = get_object_or_404(
            downstream(model).filter(kind='model_run'),
            pk=kwargs['run_pk'],
        )

        run_meta = run.current_version.metadata if run.current_version else {}

        return render(request, 'project-model-run-detail.html', {
            'entity': project,
            'model_entity': model,
            'run_entity': run,
            'run_meta': run_meta,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
