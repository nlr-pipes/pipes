from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.metadata_submission import MetadataFormError, apply_and_validate_metadata
from pipes.catalog.helpers.visibility import user_can_edit_master
from pipes.domain.models import Entity, EntityVersion
from pipes.family.helpers.metadata_form import build_metadata_form_fields
from pipes.family.utils import get_catalog_schema_class, get_kind_label

MASTER_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master',
    'catalog_dataset': 'mycatalog_dataset_master',
}
LIST_URL_NAMES = {
    'catalog_model': 'mycatalog_model_list',
    'catalog_dataset': 'mycatalog_dataset_list',
}


class CatalogMasterEditView(LoginRequiredMixin, View):
    """Edit the master's current version in place (ADR 0029 §4). No new
    EntityVersion is created and no catalog copy changes."""

    def _entity(self, request, entity_pk, kind):
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        if not entity.is_active:
            raise Http404
        if not user_can_edit_master(request.user, entity):
            raise PermissionDenied
        return entity

    def get(self, request, entity_pk, kind, *args, **kwargs):
        entity = self._entity(request, entity_pk, kind)
        return self._render(request, entity, kind)

    def post(self, request, entity_pk, kind, *args, **kwargs):
        entity = self._entity(request, entity_pk, kind)
        with transaction.atomic():
            version = (EntityVersion.objects.select_for_update()
                       .filter(entity=entity, is_current=True).first())
            if version is None:
                raise Http404
            try:
                new_metadata = apply_and_validate_metadata(
                    version.metadata, entity.family, kind, request.POST)
            except MetadataFormError as exc:
                return self._render(request, entity, kind, error=exc.message,
                                    attempted=exc.attempted)
            version.metadata = new_metadata
            version.updated_by = request.user
            version.save()
        messages.success(request, 'Your changes were saved to the master.')
        return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))

    def _render(self, request, entity, kind, error=None, attempted=None):
        version = entity.current_version
        meta = attempted if attempted is not None else (version.metadata if version else {})
        schema_class = get_catalog_schema_class(entity.family, kind)
        ctx = {
            'entity': entity,
            'kind': kind,
            'kind_label': get_kind_label(entity.family, kind),
            'kind_label_plural': get_kind_label(entity.family, kind, plural=True),
            'list_url_name': LIST_URL_NAMES[kind],
            'master_url': reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}),
            'display_name': (version.metadata.get('display_name') or version.metadata.get('name')
                             if version else None) or entity.name,
            'error': error,
        }
        if schema_class is None:
            ctx['error'] = error or (
                f"No schema is registered for family '{entity.family}'. "
                'Metadata cannot be edited until the family is synced '
                '(run the sync_families management command).')
        else:
            form = build_metadata_form_fields(meta, schema_class)
            ctx['identity_fields'] = form['identity']
            ctx['metadata_fields'] = form['fields']
        return render(request, 'catalog-master-edit.html', ctx)
