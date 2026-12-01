from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.entity_view import entity_view_context
from pipes.domain.helpers.stage import stage_context
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream
from django.db.models import Prefetch


class ProjectDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        project_run = get_object_or_404(
            downstream(project).filter(kind='project_run'),
            pk=kwargs['run_pk'],
        )
        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )
        model_run = get_object_or_404(
            Entity.objects.filter(
                pk__in=model.outgoing_relationships.filter(label='performs').values_list('target_id', flat=True),
                kind='model_run',
            ),
            pk=kwargs['model_run_pk'],
        )
        dataset = get_object_or_404(
            Entity.objects.filter(
                pk__in=model_run.outgoing_relationships.filter(label='produced').values_list('target_id', flat=True),
                kind='dataset',
            ),
            pk=kwargs['ds_pk'],
        )

        ds_meta = dataset.current_version.metadata if dataset.current_version else {}

        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=2)
        is_editor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=3)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=5)

        # Fetch tasks that used this dataset (dataset is source, task is target)
        task_ids = dataset.outgoing_relationships.filter(
            label='used'
        ).values_list('target_id', flat=True)
        task_entities = list(
            Entity.objects.filter(pk__in=task_ids, kind='task')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )
        tasks = []
        for t in task_entities:
            tmeta = t.current_versions[0].metadata if t.current_versions else {}
            tasks.append({
                'entity': t,
                'name': tmeta.get('name', t.name),
                'label': tmeta.get('label', ''),
                'status': tmeta.get('status', ''),
            })
        tasks.sort(key=lambda x: x['name'])

        return render(request, 'project-dataset-detail.html', {
            'entity': project,
            'run_entity': project_run,
            'model_entity': model,
            'model_run_entity': model_run,
            'ds_entity': dataset,
            'ds_meta': ds_meta,
            'entity_view': entity_view_context(dataset),
            **stage_context(dataset),
            'tasks': tasks,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'is_contributor': is_contributor,
            'is_editor': is_editor,
            'is_admin': is_admin,
        })
