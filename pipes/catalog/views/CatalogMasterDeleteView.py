from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.helpers.lifecycle import append_history
from pipes.catalog.models import CatalogItem
from pipes.common.helpers.storage import delete_stored
from pipes.domain.models import Entity

LIST_URL_NAMES = {
    'catalog_model': 'mycatalog_model_list',
    'catalog_dataset': 'mycatalog_dataset_list',
}


class CatalogMasterDeleteView(LoginRequiredMixin, View):
    """Delete a master (ADR 0029 §5). A master still held by any catalog copy
    (archived included) is retired instead, so the copies stay usable."""

    http_method_names = ['post', 'options']

    def post(self, request, entity_pk, kind, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        if not (request.user.is_superuser
                or user_has_role_on_object(request.user, entity, min_level=5)):
            raise PermissionDenied
        if not entity.is_active:
            # A replayed or second Delete on a retired master writes nothing.
            messages.info(request, 'This master is already retired.')
            return redirect(reverse(LIST_URL_NAMES[kind]))
        with transaction.atomic():
            copies = list(CatalogItem.objects.select_for_update().filter(entity=entity))
            if copies:
                entity.is_active = False
                entity.save()
                for copy in copies:
                    append_history(copy, request.user, 'Master retired')
                    copy.save(update_fields=['note'])
                count = len(copies)
                messages.success(
                    request,
                    'Retired. 1 catalog still holds a copy.' if count == 1
                    else f'Retired. {count} catalogs still hold a copy.')
            else:
                for version in entity.versions.all():
                    if version.logo:
                        delete_stored(version.logo.name)
                entity.versions.all().delete()
                entity.delete()
                messages.success(request, 'The master was deleted.')
        return redirect(reverse(LIST_URL_NAMES[kind]))
