from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.visibility import is_catalog_admin
from pipes.catalog.models import Catalog, CatalogItem


class CatalogItemRemoveView(LoginRequiredMixin, View):
    """Catalog Admin removes a copy: delete (never curated), archive, or
    delete permanently with the item's name typed (ADR 0029 §5)."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, item_pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not is_catalog_admin(request.user, catalog):
            raise PermissionDenied
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity'), pk=item_pk, catalog=catalog)
        mode = request.POST.get('mode', '')
        name = item.entity.name
        try:
            if mode == 'archive':
                lifecycle.archive(item, request.user)
                messages.success(request, f'Archived {name}. You can restore it later.')
            elif mode == 'delete':
                if item.has_live or item.curated_at is not None:
                    raise TransitionError('Choose Archive or Delete permanently.')
                self._delete(item)
                messages.success(request, f'Removed {name} from {catalog.name}.')
            elif mode == 'delete_permanently':
                if request.POST.get('confirm_name', '') != name:
                    raise TransitionError(
                        "Type the item's name exactly to delete it permanently.")
                self._delete(item)
                messages.success(request, f'Permanently deleted {name} from {catalog.name}.')
            else:
                raise TransitionError('Choose Archive or Delete permanently.')
        except TransitionError as exc:
            messages.error(request, exc.message)
        return redirect('catalog_detail', pk=catalog.pk)

    @staticmethod
    def _delete(item):
        with transaction.atomic():
            CatalogItem.objects.select_for_update().filter(pk=item.pk).delete()
