from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.stage import stage_contexts
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


class ProjectRunListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        run_entities = list(Entity.objects.filter(
            incoming_relationships__source=entity,
            incoming_relationships__label='runs',
        ).prefetch_related(
            Prefetch(
                'versions',
                queryset=EntityVersion.objects.filter(is_current=True),
                to_attr='current_versions',
            )
        ).order_by('name'))

        model_count_map = {
            row['source_id']: row['n']
            for row in EntityRelationship.objects
            .filter(source__in=run_entities, label='requires')
            .values('source_id')
            .annotate(n=Count('id'))
        }

        stages = stage_contexts(run_entities)

        project_runs = [
            {
                'entity': run,
                'meta': run.current_versions[0].metadata if run.current_versions else {},
                'model_count': model_count_map.get(run.pk, 0),
                **stages[run.pk],
            }
            for run in run_entities
        ]

        is_editor = request.user.is_superuser or user_has_role_on_object(request.user, entity, min_level=3)

        return render(request, 'project-run-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'project_runs': project_runs,
            'is_editor': is_editor,
        })
