from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.utils import get_user_role_on_catalog_item, get_visible_catalog_items


class CatalogDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_dataset', curated_only=False).select_related('entity')
            .prefetch_related('catalog_groups', 'catalogs'),
            pk=pk,
        )
        if not request.user.is_superuser:
            role = get_user_role_on_catalog_item(request.user, entry)
            if role is None or role.level < 5:
                raise PermissionDenied
        entity = entry.entity
        with transaction.atomic():
            # entry.delete() first to release the PROTECT FK on entity_version before entity.delete()
            entry.delete()
            entity.delete()
        return redirect(reverse('mycatalog_dataset_list'))
