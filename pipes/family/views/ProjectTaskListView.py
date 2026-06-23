from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class ProjectTaskListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        active_family = request.session.get('active_family', 'default')
        try:
            project = Entity.objects.get(pk=kwargs['pk'], family=active_family, kind='project')
        except Entity.DoesNotExist:
            messages.info(request, 'The page you were viewing belongs to a different family. Showing projects for the current family.')
            return redirect(reverse('project_list'))
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        task_entities = list(
            downstream(project)
            .filter(kind='task')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        task_ids = [t.pk for t in task_entities]

        # requires: dataset → task (dataset is source, task is target)
        dataset_by_task = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=task_ids, label='requires'
        ).select_related('source'):
            dataset_by_task[rel.target_id] = rel.source

        dataset_ids = [e.pk for e in dataset_by_task.values()]

        # produced: model_run → dataset
        model_run_by_dataset = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=dataset_ids, label='produced'
        ).select_related('source'):
            model_run_by_dataset[rel.target_id] = rel.source

        model_run_ids = [e.pk for e in model_run_by_dataset.values()]

        # performs: model → model_run
        model_by_run = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=model_run_ids, label='performs'
        ).select_related('source'):
            model_by_run[rel.target_id] = rel.source

        model_ids = [e.pk for e in model_by_run.values()]

        # requires: project_run → model
        project_run_by_model = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=model_ids, label='requires'
        ).select_related('source'):
            project_run_by_model[rel.target_id] = rel.source

        tasks = []
        for t in task_entities:
            meta = t.current_versions[0].metadata if t.current_versions else {}
            dataset = dataset_by_task.get(t.pk)
            model_run = model_run_by_dataset.get(dataset.pk) if dataset else None
            model = model_by_run.get(model_run.pk) if model_run else None
            project_run = project_run_by_model.get(model.pk) if model else None
            tasks.append({
                'entity': t,
                'name': meta.get('name', t.name),
                'label': meta.get('label', ''),
                'status': meta.get('status', ''),
                'dataset': dataset,
                'model_run': model_run,
                'model': model,
                'project_run': project_run,
            })
        tasks.sort(key=lambda x: x['name'])

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=4)

        return render(request, 'project-task-list.html', {
            'entity': project,
            'tasks': tasks,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'is_admin': is_admin,
        })
