from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.entity_view import entity_view_context
from pipes.domain.helpers.stage import stage_context
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream


class ProjectTaskDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        # IDOR guard: task must be downstream of this project
        task = get_object_or_404(
            downstream(project).filter(kind='task'),
            pk=kwargs['task_pk'],
        )

        task_meta = task.current_version.metadata if task.current_version else {}

        # Walk up ancestry: task → dataset (dataset is source of 'used' rel targeting task)
        ds_rel = EntityRelationship.objects.filter(
            target=task, label='used'
        ).select_related('source').first()
        dataset = ds_rel.source if ds_rel else None

        # dataset → model_run (model_run is source of 'produced' rel targeting dataset)
        model_run = None
        if dataset:
            mr_rel = EntityRelationship.objects.filter(
                target=dataset, label='produced'
            ).select_related('source').first()
            model_run = mr_rel.source if mr_rel else None

        # model_run → model (model is source of 'performs' rel targeting model_run)
        model = None
        if model_run:
            m_rel = EntityRelationship.objects.filter(
                target=model_run, label='performs'
            ).select_related('source').first()
            model = m_rel.source if m_rel else None

        # model → project_run (project_run is source of 'requires' rel targeting model)
        project_run = None
        if model:
            pr_rel = EntityRelationship.objects.filter(
                target=model, label='requires'
            ).select_related('source').first()
            project_run = pr_rel.source if pr_rel else None

        is_editor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=3)

        return render(request, 'project-task-detail.html', {
            'entity': project,
            'task_entity': task,
            'task_meta': task_meta,
            'entity_view': entity_view_context(task),
            **stage_context(task),
            'ds_entity': dataset,
            'model_run_entity': model_run,
            'model_entity': model,
            'run_entity': project_run,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'is_editor': is_editor,
        })
