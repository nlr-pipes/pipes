from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream


class ProjectModelRunListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        run_entities = list(
            downstream(model)
            .filter(kind='model_run')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        model_runs = []
        for r in run_entities:
            meta = r.current_versions[0].metadata if r.current_versions else {}
            model_runs.append({
                'entity': r,
                'name': meta.get('name', r.name),
                'version': meta.get('version', ''),
                'description': meta.get('description', ''),
                'notes': meta.get('notes', ''),
            })
        model_runs.sort(key=lambda x: x['name'])

        return render(request, 'project-model-run-list.html', {
            'entity': project,
            'model_entity': model,
            'model_runs': model_runs,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
