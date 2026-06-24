from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_visible_catalog_entries


class CatalogDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_dataset').select_related(
                'entity', 'entity_version', 'published_by'
            ),
            pk=pk,
        )
        entity = entry.entity
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_dataset'
        ).order_by('-created_at')
        return render(request, 'catalog-dataset-detail.html', ctx)
