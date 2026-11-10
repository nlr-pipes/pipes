from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.helpers.utils import (
    build_catalog_record_info,
    get_user_role_on_catalog_item,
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
        user = request.user

        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        # Deliberately NOT admin-inclusive: this must reflect an actual Curator
        # grant so the Curate button (shown alongside, not instead of, admin's
        # controls) only appears for genuine curators, not every admin.
        is_catalog_wide_curator = user_can_curate(user, catalog)
        is_curator = is_admin or is_catalog_wide_curator or user_can_curate_any_scope(user, catalog)
        is_viewer_only = not is_admin and not is_curator

        curation_status_by_item_id = dict(
            CatalogCurationItem.objects.filter(catalog=catalog).values_list('item_id', 'status')
        )

        def _annotate_item(item):
            is_curated_and_reachable = item.curation_entries.filter(
                catalog=catalog, status=CatalogCurationItem.Status.CURATED
            ).exists() and (user.is_authenticated or item.approved_public)
            if is_curated_and_reachable or user.is_superuser:
                item.detail_viewable = True
            else:
                role = get_user_role_on_catalog_item(user, item)
                item.detail_viewable = role is not None and role.level >= 4
            item.curate_url = reverse('catalog_item_curate', args=[catalog.pk, item.pk])

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        # Three visibility tiers (admin / curator / plain viewer), matching
        # the Catalog Manage page's permission matrix (ADR 0022 §... / merge
        # design decision 5):
        #   - admin: sees every section (even empty/no-access-group ones),
        #     full (including uncurated) item lists, full editing.
        #   - a non-admin curator scoped to at least one section: sees ONLY
        #     the section(s) they're scoped to (others omitted entirely, not
        #     shown read-only) with that section's full item list (including
        #     uncurated) and a read-only access panel.
        #   - a plain viewer (not admin, not a curator anywhere on this
        #     catalog): sees every section read-only, but each section's item
        #     list is filtered to curated-only — an uncurated item must never
        #     be visible to someone with no curation grant on that section.
        #
        # `grouped_item_ids` must be computed from EVERY CatalogGroup in the
        # catalog, regardless of whether that group is visible to the current
        # viewer — otherwise a scoped curator skipping an invisible group
        # would have that group's items misclassified as "ungrouped" and
        # shown to them anyway.
        grouped_item_ids = set()
        for group in groups:
            grouped_item_ids.update(group.items.values_list('pk', flat=True))

        groups_with_items = []
        for group in groups:
            can_curate = is_catalog_wide_curator or user_can_curate_group(user, group)
            visible_to_viewer = is_admin or can_curate or is_viewer_only
            if not visible_to_viewer:
                continue
            group_items = list(group.items.all())
            if not (is_admin or can_curate):
                # Plain-viewer tier: curated-only (ADR 0026's
                # require_binding_for_uncurated invariant — public-catalog
                # membership alone must never reveal uncurated items).
                group_items = [
                    i for i in group_items
                    if curation_status_by_item_id.get(i.pk) == CatalogCurationItem.Status.CURATED
                ]
            for item in group_items:
                _annotate_item(item)
            gw = {'group': group, 'items': group_items, 'can_curate': can_curate}
            if is_admin or can_curate:
                gw['access'] = collaborators_context(
                    request, group,
                    add_url_name='catalog_group_access_group_add',
                    revoke_url_name='catalog_group_access_group_revoke',
                    add_url_prefix_args=[catalog.pk],
                    revoke_url_prefix_args=[catalog.pk],
                    create_url_name='catalog_group_access_group_create',
                    member_add_url_name='catalog_group_access_group_member_add',
                    member_remove_url_name='catalog_group_access_group_member_remove',
                    member_role_update_url_name='catalog_group_access_group_member_role_update',
                    invite_create_url_name='catalog_group_access_group_invite_create',
                    invite_send_url_name='catalog_group_access_group_invite_send',
                    invite_revoke_url_name='catalog_group_access_group_invite_revoke',
                    invite_update_url_name='catalog_group_access_group_invite_update',
                )
                gw['access']['is_admin'] = is_admin
                gw['access']['notify_preview_url'] = reverse(
                    'catalog_group_notify_curators_preview', args=[catalog.pk, group.pk]
                )
                gw['access']['notify_send_url'] = reverse(
                    'catalog_group_notify_curators_send', args=[catalog.pk, group.pk]
                )
            groups_with_items.append(gw)

        ungrouped_can_curate = is_catalog_wide_curator or user_can_curate_ungrouped(user, catalog)
        # A scoped curator (non-admin, non-catalog-wide) who has no grant on
        # Ungrouped itself must never see the Ungrouped section at all — same
        # "omit invisible sections" rule applied to CatalogGroups above. A
        # plain viewer is a different case and still sees it, curated-only.
        ungrouped_section_visible = is_admin or ungrouped_can_curate or is_viewer_only
        if ungrouped_section_visible:
            ungrouped_qs = catalog.items.select_related('entity_version', 'entity').exclude(pk__in=grouped_item_ids)
            ungrouped_items = list(ungrouped_qs)
            if not (is_admin or ungrouped_can_curate):
                ungrouped_items = [
                    i for i in ungrouped_items
                    if curation_status_by_item_id.get(i.pk) == CatalogCurationItem.Status.CURATED
                ]
            for item in ungrouped_items:
                _annotate_item(item)
        else:
            ungrouped_items = []

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'is_viewer_only': is_viewer_only,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'ungrouped_can_curate': ungrouped_can_curate,
            'curation_status_by_item_id': curation_status_by_item_id,
            'record_info': build_catalog_record_info(catalog),
        }
        if is_admin or ungrouped_can_curate:
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            ctx['ungrouped_access'] = collaborators_context(
                request, ungrouped_scope or CatalogUngroupedScope(catalog=catalog),
                add_url_name='catalog_ungrouped_access_group_add',
                revoke_url_name='catalog_ungrouped_access_group_revoke',
                create_url_name='catalog_ungrouped_access_group_create',
                member_add_url_name='catalog_ungrouped_access_group_member_add',
                member_remove_url_name='catalog_ungrouped_access_group_member_remove',
                member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
                invite_create_url_name='catalog_ungrouped_access_group_invite_create',
                invite_send_url_name='catalog_ungrouped_access_group_invite_send',
                invite_revoke_url_name='catalog_ungrouped_access_group_invite_revoke',
                invite_update_url_name='catalog_ungrouped_access_group_invite_update',
                url_pk_override=catalog.pk,
            )
            ctx['ungrouped_access']['is_admin'] = is_admin
            ctx['ungrouped_access']['notify_preview_url'] = reverse(
                'catalog_ungrouped_notify_curators_preview', args=[catalog.pk]
            )
            ctx['ungrouped_access']['notify_send_url'] = reverse(
                'catalog_ungrouped_notify_curators_send', args=[catalog.pk]
            )

        all_visible_items = list(
            (
                get_visible_catalog_items(user, 'catalog_model', curated_only=not is_admin, catalog=catalog) |
                get_visible_catalog_items(user, 'catalog_dataset', curated_only=not is_admin, catalog=catalog)
            ).select_related('entity_version', 'entity').distinct()
        )
        ctx['all_visible_items'] = all_visible_items
        ctx.update(collaborators_context(
            request, catalog,
            add_url_name='catalog_access_group_add',
            revoke_url_name='catalog_access_group_revoke',
            create_url_name='catalog_access_group_create',
            member_add_url_name='catalog_access_group_member_add',
            member_remove_url_name='catalog_access_group_member_remove',
            member_role_update_url_name='catalog_access_group_member_role_update',
            invite_create_url_name='catalog_access_group_invite_create',
            invite_send_url_name='catalog_access_group_invite_send',
            invite_revoke_url_name='catalog_access_group_invite_revoke',
            invite_update_url_name='catalog_access_group_invite_update',
        ))
        ctx.update(_catalog_comments_context(catalog, request.user))
        return render(request, 'catalog-detail.html', ctx)
