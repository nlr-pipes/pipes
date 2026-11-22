from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.visibility import is_catalog_admin
from pipes.catalog.models import Catalog, CatalogItem


class CatalogItemRestoreView(LoginRequiredMixin, View):
    """Catalog Admin restores an archived copy to its exact prior state (ADR 0029 §5)."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, item_pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not is_catalog_admin(request.user, catalog):
            raise PermissionDenied
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity'), pk=item_pk, catalog=catalog)
        try:
            lifecycle.restore(item, request.user)
        except TransitionError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, f'Restored {item.entity.name}.')
        return redirect('catalog_detail', pk=catalog.pk)
