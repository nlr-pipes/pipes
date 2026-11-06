from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db.models import Case, IntegerField, Prefetch, When
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding
from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.helpers.utils import user_can_curate, user_can_curate_group, user_can_curate_ungrouped

# Pending items (uncurated, then in_curation) sort before curated ones.
_STATUS_ORDER = Case(
    When(status=CatalogCurationItem.Status.UNCURATED, then=0),
    When(status=CatalogCurationItem.Status.IN_CURATION, then=1),
    When(status=CatalogCurationItem.Status.CURATED, then=2),
    output_field=IntegerField(),
)


class CatalogCurationView(LoginRequiredMixin, View):
    """Per-catalog curation management page, split into one section per
    CatalogGroup plus an "Ungrouped Items" section (ADR 0020 §6, ADR 0021).

    Curator is a plain role+binding check (no dedicated auto-named curator
    groups) — see ADR 0021. Each section independently gates:
      - collaborator/role management: Admin always sees it; a non-admin
        curator scoped to that exact section (CatalogGroup or the
        CatalogUngroupedScope) sees the same panel read-only (template
        rendering of the read-only state lands in a later task), via the
        same `collaborators_context()`/`partials/collaborators.html` panel
        used by CatalogDetailView, reused here with `access['is_admin']`
        always reflecting the viewer's own catalog-wide admin status.
      - the item list + edit action (visible/enabled only for a viewer who
        can curate THIS specific section: catalog-wide curator, or a
        curator scoped to this exact CatalogGroup/CatalogUngroupedScope —
        never Admin alone, per ADR 0020 §1).

    The "Ungrouped Items" section always carries an `access` key whenever the
    section itself is visible (to an admin, or to anyone who can curate it),
    even when no `CatalogUngroupedScope` row has been persisted yet — in that
    case an unsaved, in-memory `CatalogUngroupedScope(catalog=catalog)`
    instance (pk=None) is passed to `collaborators_context` so the access
    area renders its empty-state "+ Access Group" callout. This GET view
    never creates or saves a `CatalogUngroupedScope` row itself; get-or-create
    only happens from the four ungrouped-scope access-management views, on
    POST.

    A non-admin, non-catalog-wide-curator sees ONLY the sections they are
    explicitly scoped to curate — other sections are omitted entirely, not
    shown read-only.
    """

    def get(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        is_catalog_curator = user_can_curate(user, catalog)

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.select_related('entity', 'entity_version'),
        )
        catalog_groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        for cg in catalog_groups:
            grouped_item_ids.update(i.pk for i in cg.items.all())

        curation_qs = (
            CatalogCurationItem.objects.filter(catalog=catalog)
            .select_related('item__entity', 'item__entity_version')
            .annotate(status_order=_STATUS_ORDER)
            .order_by('status_order', '-item__created_at')
        )
        curation_items_by_item_id = {c.item_id: c for c in curation_qs}

        sections = []
        for cg in catalog_groups:
            can_curate = is_catalog_curator or user_can_curate_group(user, cg)
            visible = is_admin or can_curate
            if not visible:
                continue
            item_ids = [i.pk for i in cg.items.all()]
            section = {
                'kind': 'group',
                'catalog_group': cg,
                'label': cg.name,
                'can_curate': can_curate,
                'curation_items': [curation_items_by_item_id[i] for i in item_ids if i in curation_items_by_item_id],
            }
            if is_admin or can_curate:
                section['access'] = collaborators_context(
                    request, cg,
                    add_url_name='catalog_group_access_group_add',
                    revoke_url_name='catalog_group_access_group_revoke',
                    create_url_name='catalog_group_access_group_create',
                    member_add_url_name='catalog_group_access_group_member_add',
                    member_remove_url_name='catalog_group_access_group_member_remove',
                    member_role_update_url_name='catalog_group_access_group_member_role_update',
                    add_url_prefix_args=[catalog.pk],
                    revoke_url_prefix_args=[catalog.pk],
                )
                section['access']['is_admin'] = is_admin
            sections.append(section)

        # Ungrouped items are curatable only by a catalog-wide Curator or an
        # ungrouped-scope Curator (the dedicated CatalogUngroupedScope binding).
        ungrouped_can_curate = is_catalog_curator or user_can_curate_ungrouped(user, catalog)
        ungrouped_visible = is_admin or ungrouped_can_curate
        if ungrouped_visible:
            ungrouped_ids = [i for i in curation_items_by_item_id if i not in grouped_item_ids]
            section = {
                'kind': 'ungrouped',
                'catalog_group': None,
                'label': 'Ungrouped Items',
                'can_curate': ungrouped_can_curate,
                'curation_items': [curation_items_by_item_id[i] for i in ungrouped_ids],
            }
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            if is_admin or ungrouped_can_curate:
                section['access'] = collaborators_context(
                    request, ungrouped_scope or CatalogUngroupedScope(catalog=catalog),
                    add_url_name='catalog_ungrouped_access_group_add',
                    revoke_url_name='catalog_ungrouped_access_group_revoke',
                    create_url_name='catalog_ungrouped_access_group_create',
                    member_add_url_name='catalog_ungrouped_access_group_member_add',
                    member_remove_url_name='catalog_ungrouped_access_group_member_remove',
                    member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
                    url_pk_override=catalog.pk,
                )
                section['access']['is_admin'] = is_admin
            sections.append(section)

        if not sections:
            raise PermissionDenied

        catalog_ct = ContentType.objects.get_for_model(Catalog)
        catalog_wide_group_ids = GroupResourceBinding.objects.filter(
            content_type=catalog_ct, object_id=catalog.pk
        ).values_list('group_id', flat=True)
        catalog_wide_curators = list(GroupMembership.objects.filter(
            group_id__in=catalog_wide_group_ids, role__name='Curator'
        ).select_related('user').order_by('user__email'))

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_admin or is_catalog_curator or any(s['can_curate'] for s in sections),
            'sections': sections,
            'catalog_wide_curators': catalog_wide_curators,
        }
        if is_admin:
            ctx['access'] = collaborators_context(
                request, catalog,
                add_url_name='catalog_access_group_add',
                revoke_url_name='catalog_access_group_revoke',
                create_url_name='catalog_access_group_create',
                member_add_url_name='catalog_access_group_member_add',
                member_remove_url_name='catalog_access_group_member_remove',
                member_role_update_url_name='catalog_access_group_member_role_update',
            )

        return render(request, 'catalog-curation.html', ctx)
