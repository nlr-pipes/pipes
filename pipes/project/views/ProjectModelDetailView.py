from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.entity_view import entity_view_context
from pipes.domain.helpers.stage import stage_context
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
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

        # Use direct performs relationship instead of downstream() to scope
        # model_run entities strictly to this model (not the full project subgraph)
        run_ids = model.outgoing_relationships.filter(
            label='performs'
        ).values_list('target_id', flat=True)
        run_entities = list(
            Entity.objects.filter(pk__in=run_ids, kind='model_run')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )
        # Bulk-fetch dataset counts per model run (model_run 'produced' dataset)
        run_id_list = [r.pk for r in run_entities]
        from django.db.models import Count
        dataset_counts = dict(
            EntityRelationship.objects.filter(
                source_id__in=run_id_list,
                label='produced',
            ).values('source_id').annotate(n=Count('id')).values_list('source_id', 'n')
        )

        model_runs = []
        for r in run_entities:
            rmeta = r.current_versions[0].metadata if r.current_versions else {}
            model_runs.append({
                'entity': r,
                'name': rmeta.get('name', r.name),
                'version': rmeta.get('version', ''),
                'description': rmeta.get('description', ''),
                'dataset_count': dataset_counts.get(r.pk, 0),
            })
        model_runs.sort(key=lambda x: x['name'])

        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=2)
        is_editor = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=3)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=5)

        return render(request, 'project-model-detail.html', {
            'entity': project,
            'family': project.family,
            'kind': project.kind,
            'list_url': reverse('project_list'),
            'model_entity': model,
            'model_meta': meta,
            'entity_view': entity_view_context(model),
            **stage_context(model),
            'affiliated_team': affiliated_team,
            'model_runs': model_runs,
            'is_contributor': is_contributor,
            'is_editor': is_editor,
            'is_admin': is_admin,
        })
