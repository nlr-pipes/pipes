from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages import success
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


class CatalogUpdateView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=4):
            raise PermissionDenied

        name = request.POST.get('name', '').strip()
        if not name:
            return HttpResponseBadRequest('Name is required.')
        description = request.POST.get('description', '').strip()
        is_public = request.POST.get('is_public') == 'on'

        # Kept existing group PKs and their new names
        kept_group_ids = request.POST.getlist('group_ids')
        kept_group_names = request.POST.getlist('group_names')
        new_group_names = request.POST.getlist('new_group_names')

        with transaction.atomic():
            # Update catalog metadata
            catalog.name = name
            catalog.description = description
            catalog.is_public = is_public
            catalog.save()

            # Collect items from groups that will be deleted so they stay in catalog.items
            existing_groups = list(CatalogGroup.objects.filter(catalog=catalog).prefetch_related('items'))
            kept_ids_set = set(int(i) for i in kept_group_ids if i.isdigit())
            deleted_group_item_ids = set()
            for group in existing_groups:
                if group.pk not in kept_ids_set:
                    deleted_group_item_ids.update(item.pk for item in group.items.all())
                    group.delete()

            # Rename kept groups and reconcile their items
            surviving_groups = list(CatalogGroup.objects.filter(catalog=catalog))
            group_by_id = {g.pk: g for g in surviving_groups}
            for idx, gid in enumerate(kept_group_ids):
                if not gid.isdigit():
                    continue
                group = group_by_id.get(int(gid))
                if group is None:
                    continue
                if idx < len(kept_group_names):
                    new_name = kept_group_names[idx].strip()
                    if new_name:
                        group.name = new_name
                        group.save()
                item_pks = request.POST.getlist(f'group_{gid}_items')
                items = list(CatalogItem.objects.filter(pk__in=[p for p in item_pks if p.isdigit()]))
                group.items.set(items)

            # Create new groups and assign their items
            max_order = max((g.order for g in surviving_groups), default=0)
            for idx, new_name in enumerate(new_group_names):
                new_name = new_name.strip()
                if not new_name:
                    continue
                max_order += 1
                new_group = CatalogGroup.objects.create(
                    catalog=catalog, name=new_name, order=max_order,
                )
                item_pks = request.POST.getlist(f'new_group_{idx}_items')
                items = list(CatalogItem.objects.filter(pk__in=[p for p in item_pks if p.isdigit()]))
                new_group.items.set(items)

            # Reconcile catalog.items: union of all group items + ungrouped items + items from deleted groups
            ungrouped_pks = request.POST.getlist('ungrouped_items')
            ungrouped_items = list(CatalogItem.objects.filter(pk__in=[p for p in ungrouped_pks if p.isdigit()]))
            all_groups = list(CatalogGroup.objects.filter(catalog=catalog).prefetch_related('items'))
            all_item_ids = set(i.pk for g in all_groups for i in g.items.all())
            all_item_ids.update(i.pk for i in ungrouped_items)
            all_item_ids.update(deleted_group_item_ids)
            catalog.items.set(list(CatalogItem.objects.filter(pk__in=all_item_ids)))

        success(request, f'Catalog "{catalog.name}" updated successfully.')
        return redirect(reverse('catalog_detail', args=[catalog.pk]))
