from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.stage import stage_contexts
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream


class ProjectModelListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        model_entities = list(
            downstream(entity)
            .filter(kind='model')
            .prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            )
        )

        # Bulk-fetch parent runs for all models (run 'requires' model)
        model_ids = [m.pk for m in model_entities]
        run_by_model = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=model_ids,
            label='requires',
        ).select_related('source'):
            run_by_model[rel.target_id] = rel.source

        # Bulk-fetch model run counts per model (model 'performs' model_run)
        from django.db.models import Count
        run_counts = dict(
            EntityRelationship.objects.filter(
                source_id__in=model_ids,
                label='performs',
            ).values('source_id').annotate(n=Count('id')).values_list('source_id', 'n')
        )

        stages = stage_contexts(model_entities)
        models = []
        for m in model_entities:
            meta = m.current_versions[0].metadata if m.current_versions else {}
            run = run_by_model.get(m.pk)
            models.append({
                'entity': m,
                'name': meta.get('name', m.name),
                'type': meta.get('type', ''),
                'description': meta.get('description', ''),
                'scheduled_start': meta.get('scheduled_start', ''),
                'scheduled_end': meta.get('scheduled_end', ''),
                'run': run,
                'model_run_count': run_counts.get(m.pk, 0),
                **stages[m.pk],
            })

        models.sort(key=lambda m: m['name'])

        return render(request, 'project-model-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'models': models,
        })
