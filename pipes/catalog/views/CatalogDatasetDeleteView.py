from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_items(request.user, 'catalog_dataset').select_related('entity'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        with transaction.atomic():
            # entry.delete() first to release the PROTECT FK on entity_version before entity.delete()
            entry.delete()
            entity.delete()
        return redirect(reverse('catalog_dataset_list'))
