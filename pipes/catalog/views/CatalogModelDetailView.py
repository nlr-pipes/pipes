from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items
from pipes.family.common.metadata_display import build_metadata_sections
from pipes.family.utils import get_catalog_schema_class


class CatalogModelDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        role = None
        # First attempt: curated_only=True (fast path for non-admins)
        qs = get_visible_catalog_items(request.user, 'catalog_model', curated_only=True)
        entry = qs.select_related('entity', 'entity_version', 'created_by').prefetch_related(
            'catalog_groups', 'catalogs'
        ).filter(pk=pk).first()

        if entry is None:
            # Item not found in curated set — check if user is admin and item exists but not yet curated
            qs_all = get_visible_catalog_items(request.user, 'catalog_model', curated_only=False)
            entry = get_object_or_404(
                qs_all.select_related('entity', 'entity_version', 'created_by')
                .prefetch_related('catalog_groups', 'catalogs'),
                pk=pk,
            )
            role = get_user_role_on_catalog_item(request.user, entry)
            # Admin or Curator may view an item not yet curated (e.g. a group-scoped
            # Curator reviewing an item in their own section, ADR 0020/0021).
            if not request.user.is_superuser and (role is None or role.level < 4):
                from django.http import Http404
                raise Http404

        entity = entry.entity
        if role is None:
            role = get_user_role_on_catalog_item(request.user, entry)
        is_admin = request.user.is_superuser or (role is not None and role.level >= 5)

        meta = entry.entity_version.metadata
        schema_class = get_catalog_schema_class(entity.family, 'catalog_model')
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': meta,
            'metadata_sections': build_metadata_sections(meta, schema_class),
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.configs.filter(
            context_kind='catalog_model'
        ).order_by('-created_at')
        ctx['is_admin'] = request.user.is_superuser or (role is not None and role.level >= 5)
        return render(request, 'catalog-model-detail.html', ctx)
