from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion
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

        models = []
        for m in model_entities:
            meta = m.current_versions[0].metadata if m.current_versions else {}
            models.append({
                'entity': m,
                'name': meta.get('name', m.name),
                'type': meta.get('type', ''),
                'description': meta.get('description', ''),
                'scheduled_start': meta.get('scheduled_start', ''),
                'scheduled_end': meta.get('scheduled_end', ''),
            })

        models.sort(key=lambda m: m['name'])

        return render(request, 'project/project-model-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'models': models,
        })
