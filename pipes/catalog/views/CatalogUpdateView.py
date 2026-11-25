from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages import success
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.visibility import is_catalog_admin
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


def _pks(values):
    return {int(v) for v in values if v.isdecimal()}


class CatalogUpdateView(LoginRequiredMixin, View):
    """Edits catalog metadata, visibility, groups and group assignment
    (ADR 0029 §9). It never adds or removes items: those go through
    catalog_item_add / catalog_item_remove.

    Group assignment: `group_<gid>_items` / `new_group_<idx>_items` set the
    listed items' group, and `ungrouped_items` clears it. Items not listed keep
    their group. Only this catalog's items and groups are touched; any other pk
    is ignored (IDOR guard)."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not is_catalog_admin(request.user, catalog):
            raise PermissionDenied

        name = request.POST.get('name', '').strip()
        if not name:
            return HttpResponseBadRequest('Name is required.')
        description = request.POST.get('description', '').strip()
        is_public = request.POST.get('is_public') == 'public'

        kept_group_ids = request.POST.getlist('group_ids')
        kept_group_names = request.POST.getlist('group_names')
        new_group_names = request.POST.getlist('new_group_names')

        with transaction.atomic():
            catalog.name = name
            catalog.description = description
            catalog.is_public = is_public
            catalog.updated_by = request.user
            catalog.save()

            catalog_items = CatalogItem.objects.filter(catalog=catalog)
            own_item_ids = set(catalog_items.values_list('pk', flat=True))

            def assign(field_name, group):
                ids = _pks(request.POST.getlist(field_name)) & own_item_ids
                if ids:
                    catalog_items.filter(pk__in=ids).update(group=group)

            # Groups missing from group_ids are deleted; their items become ungrouped.
            kept_ids = _pks(kept_group_ids)
            for group in CatalogGroup.objects.filter(catalog=catalog).exclude(pk__in=kept_ids):
                catalog_items.filter(group=group).update(group=None)
                group.delete()

            assign('ungrouped_items', None)

            group_by_id = {g.pk: g for g in CatalogGroup.objects.filter(catalog=catalog)}
            for idx, gid in enumerate(kept_group_ids):
                group = group_by_id.get(int(gid)) if gid.isdecimal() else None
                if group is None:
                    continue
                if idx < len(kept_group_names):
                    new_name = kept_group_names[idx].strip()
                    if new_name and new_name != group.name:
                        group.name = new_name
                        group.save(update_fields=['name'])
                assign(f'group_{gid}_items', group)

            max_order = max((g.order for g in group_by_id.values()), default=0)
            for idx, new_name in enumerate(new_group_names):
                new_name = new_name.strip()
                if not new_name:
                    continue
                max_order += 1
                new_group = CatalogGroup.objects.create(
                    catalog=catalog, name=new_name, order=max_order,
                )
                assign(f'new_group_{idx}_items', new_group)

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True})

        success(request, f'Catalog "{catalog.name}" updated successfully.')
        return redirect(reverse('catalog_detail', args=[catalog.pk]))
