from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Case, IntegerField, Prefetch, When
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.utils import (
    curator_scope_context,
    find_curator_group,
    find_group_curator_group,
    find_ungrouped_curator_group,
    user_can_curate,
    user_can_curate_group,
    user_can_curate_ungrouped,
)

# Pending items (uncurated, then in_curation) sort before curated ones.
_STATUS_ORDER = Case(
    When(status=CatalogCurationItem.Status.UNCURATED, then=0),
    When(status=CatalogCurationItem.Status.IN_CURATION, then=1),
    When(status=CatalogCurationItem.Status.CURATED, then=2),
    output_field=IntegerField(),
)


class CatalogCurationView(LoginRequiredMixin, View):
    """Per-catalog curation management page, split into one section per
    CatalogGroup plus an "Ungrouped Items" section — see ADR 0020 §6, extended
    with per-section curator scoping.

    Each section independently gates:
      - curator assignment (Admin-only — Admin manages every section, even
        ones they can't personally curate)
      - the item list + edit action (visible/enabled only for a viewer who can
        curate THIS specific section: catalog-wide curator, or a curator
        scoped to this exact section — never Admin alone, per ADR 0020 §1).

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

        catalog_wide_group = find_curator_group(catalog) if is_admin else None
        catalog_wide_ctx = (
            curator_scope_context(catalog_wide_group, 'catalog_curator_add', 'catalog_curator_remove', [catalog.pk])
            if is_admin else {}
        )
        catalog_wide_members = catalog_wide_ctx.get('curator_members', [])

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
            if is_admin:
                section.update(curator_scope_context(
                    find_group_curator_group(cg),
                    'catalog_group_curator_add', 'catalog_group_curator_remove', [catalog.pk, cg.pk],
                    extra_members=catalog_wide_members,
                ))
            sections.append(section)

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
            if is_admin:
                section.update(curator_scope_context(
                    find_ungrouped_curator_group(catalog),
                    'catalog_ungrouped_curator_add', 'catalog_ungrouped_curator_remove', [catalog.pk],
                    extra_members=catalog_wide_members,
                ))
            sections.append(section)

        if not sections:
            raise PermissionDenied

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_admin or is_catalog_curator or any(s['can_curate'] for s in sections),
            'sections': sections,
        }
        if is_admin:
            ctx['curator_members'] = catalog_wide_members
            ctx['catalog_curator_add_url'] = catalog_wide_ctx['add_url']

        return render(request, 'catalog-curation.html', ctx)
