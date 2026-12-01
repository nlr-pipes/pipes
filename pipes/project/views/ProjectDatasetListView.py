from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.stage import stage_contexts
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class ProjectDatasetListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        active_family = request.session.get('active_family', 'default')
        try:
            project = Entity.objects.get(pk=kwargs['pk'], family=active_family, kind='project')
        except Entity.DoesNotExist:
            messages.info(request, 'The page you were viewing belongs to a different family. Showing projects for the current family.')
            return redirect(reverse('project_list'))
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        dataset_entities = list(
            downstream(project)
            .filter(kind='dataset')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        # Bulk-fetch ancestry for all datasets via relationship walk
        ds_ids = [d.pk for d in dataset_entities]

        # produced: model_run → dataset
        model_run_by_ds = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=ds_ids, label='produced'
        ).select_related('source'):
            model_run_by_ds[rel.target_id] = rel.source

        model_run_ids = [e.pk for e in model_run_by_ds.values()]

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

        stages = stage_contexts(dataset_entities)
        datasets = []
        for d in dataset_entities:
            meta = d.current_versions[0].metadata if d.current_versions else {}
            model_run = model_run_by_ds.get(d.pk)
            model = model_by_run.get(model_run.pk) if model_run else None
            project_run = project_run_by_model.get(model.pk) if model else None
            datasets.append({
                'entity': d,
                'name': meta.get('name', d.name),
                'version': meta.get('version', ''),
                'data_format': meta.get('data_format', ''),
                'model_run': model_run,
                'model': model,
                'project_run': project_run,
                **stages[d.pk],
            })
        datasets.sort(key=lambda x: x['name'])

        return render(request, 'project-dataset-list.html', {
            'entity': project,
            'datasets': datasets,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
