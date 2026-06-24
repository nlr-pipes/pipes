from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_entries


class CatalogDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_dataset').select_related('entity'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        with transaction.atomic():
            # Delete CatalogEntry first to release the PROTECT FK on EntityVersion,
            # then delete Entity which cascades to its EntityVersion rows.
            entry.delete()
            entity.delete()
        return redirect(reverse('catalog_dataset_list'))
