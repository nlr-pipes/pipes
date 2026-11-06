from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.helpers.utils import (
    get_visible_catalog_items,
    get_visible_catalogs,
    user_can_curate,
    user_can_curate_any_scope,
    user_can_curate_group,
    user_can_curate_ungrouped,
)
from pipes.catalog.views.CatalogCommentAddView import _catalog_comments_context


class CatalogDetailView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
        is_catalog_wide_curator = is_admin or user_can_curate(request.user, catalog)
        is_curator = is_catalog_wide_curator or user_can_curate_any_scope(request.user, catalog)

        curation_status_by_item_id = dict(
            CatalogCurationItem.objects.filter(catalog=catalog).values_list('item_id', 'status')
        )

        def _is_curated(item):
            return curation_status_by_item_id.get(item.pk) == CatalogCurationItem.Status.CURATED

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        # Curation status is per-catalog (ADR 0020). A section-scoped curator sees
        # not-yet-curated items only within their own section (or catalog-wide, via
        # is_catalog_wide_curator) — not every other section's uncurated items too.
        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            group_can_see_uncurated = (
                is_catalog_wide_curator or user_can_curate_group(request.user, group)
            )
            group_items = list(group.items.all())
            grouped_item_ids.update(i.pk for i in group_items)
            items = group_items if group_can_see_uncurated else [i for i in group_items if _is_curated(i)]
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_can_see_uncurated = (
            is_catalog_wide_curator or user_can_curate_ungrouped(request.user, catalog)
        )
        ungrouped_qs = catalog.items.select_related('entity_version', 'entity').exclude(pk__in=grouped_item_ids)
        ungrouped_items = (
            list(ungrouped_qs) if ungrouped_can_see_uncurated else [i for i in ungrouped_qs if _is_curated(i)]
        )

        all_visible_items = list(
            (
                get_visible_catalog_items(request.user, 'catalog_model', curated_only=not is_admin, catalog=catalog) |
                get_visible_catalog_items(request.user, 'catalog_dataset', curated_only=not is_admin, catalog=catalog)
            ).select_related('entity_version', 'entity').distinct()
        )

        # Embed per-group access context for "Manage Access" modals.
        # is_admin is inherited from the parent catalog (CatalogGroup has no own bindings for ownership).
        for gw in groups_with_items:
            cg = gw['group']
            gw['access'] = collaborators_context(
                request, cg,
                add_url_name='catalog_group_access_group_add',
                revoke_url_name='catalog_group_access_group_revoke',
                add_url_prefix_args=[catalog.pk],
                revoke_url_prefix_args=[catalog.pk],
                create_url_name='catalog_group_access_group_create',
                member_add_url_name='catalog_group_access_group_member_add',
                member_remove_url_name='catalog_group_access_group_member_remove',
                member_role_update_url_name='catalog_group_access_group_member_role_update',
            )
            gw['access']['is_admin'] = is_admin

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'all_visible_items': all_visible_items,
            'curation_status_by_item_id': curation_status_by_item_id,
        }
        ctx.update(collaborators_context(
            request, catalog,
            add_url_name='catalog_access_group_add',
            revoke_url_name='catalog_access_group_revoke',
            create_url_name='catalog_access_group_create',
            member_add_url_name='catalog_access_group_member_add',
            member_remove_url_name='catalog_access_group_member_remove',
            member_role_update_url_name='catalog_access_group_member_role_update',
        ))
        ctx.update(_catalog_comments_context(catalog, request.user))
        return render(request, 'catalog-detail.html', ctx)
