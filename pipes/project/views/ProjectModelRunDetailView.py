from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.entity_view import entity_view_context
from pipes.domain.helpers.stage import stage_context
from django.db.models import Prefetch
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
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
            Entity.objects.filter(pk__in=model.outgoing_relationships.filter(label="performs").values_list("target_id", flat=True), kind="model_run"),
            pk=kwargs['run_pk'],
        )

        run_meta = run.current_version.metadata if run.current_version else {}

        # Resolve project_run for dataset detail URL (model → project_run via requires)
        project_run_rel = EntityRelationship.objects.filter(
            target=model, label='requires'
        ).select_related('source').first()
        project_run = project_run_rel.source if project_run_rel else None

        # Fetch datasets produced by this model run
        dataset_ids = run.outgoing_relationships.filter(
            label='produced'
        ).values_list('target_id', flat=True)
        dataset_entities = list(
            Entity.objects.filter(pk__in=dataset_ids, kind='dataset')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )
        datasets = []
        for d in dataset_entities:
            dmeta = d.current_versions[0].metadata if d.current_versions else {}
            datasets.append({
                'entity': d,
                'name': dmeta.get('name', d.name),
                'version': dmeta.get('version', ''),
                'data_format': dmeta.get('data_format', ''),
                'description': dmeta.get('description', ''),
            })
        datasets.sort(key=lambda x: x['name'])

        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=2)
        is_editor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=3)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=5)

        return render(request, 'project-model-run-detail.html', {
            'entity': project,
            'model_entity': model,
            'project_run_entity': project_run,
            'run_entity': run,
            'run_meta': run_meta,
            'entity_view': entity_view_context(run),
            **stage_context(run),
            'datasets': datasets,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'is_contributor': is_contributor,
            'is_editor': is_editor,
            'is_admin': is_admin,
        })
