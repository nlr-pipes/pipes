from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items


class CatalogDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_dataset').select_related(
                'entity', 'entity_version', 'created_by'
            ).prefetch_related('catalog_groups', 'catalogs'),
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
        role = get_user_role_on_catalog_item(request.user, entry)
        ctx['is_admin'] = request.user.is_superuser or (role is not None and role.level >= 4)
        return render(request, 'catalog-dataset-detail.html', ctx)
