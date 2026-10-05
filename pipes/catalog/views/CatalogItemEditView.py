from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.models import CatalogItem
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items

VALID_STATUSES = {s.value for s in CatalogItem.Status}


class CatalogItemEditView(LoginRequiredMixin, View):
    """Admin-only edit page for a CatalogItem — updates metadata in-place and status."""

    kind_map = {
        'catalog_model': {
            'detail_url_name': 'catalog_model_detail',
            'fields': ['name', 'display_name', 'catalog_schema', 'schema_version',
                       'type', 'description'],
        },
        'catalog_dataset': {
            'detail_url_name': 'catalog_dataset_detail',
            'fields': ['name', 'display_name', 'description', 'version',
                       'previous_version', 'data_format', 'resource_url'],
        },
    }

    def _resolve(self, request, pk, kind):
        qs = get_visible_catalog_items(request.user, kind, curated_only=False)
        entry = get_object_or_404(
            qs.select_related('entity', 'entity_version', 'created_by')
            .prefetch_related('catalog_groups', 'catalogs'),
            pk=pk,
        )
        if not request.user.is_superuser:
            role = get_user_role_on_catalog_item(request.user, entry)
            if role is None or role.level < 4:
                raise PermissionDenied
        return entry

    def _context(self, entry, kind, **extra):
        """Base template context shared by GET and both POST render paths.

        `description` is `str` under the default family's catalog schemas but
        `list[str]` under IFAC's `ToolSchema` (one entry per paragraph). The
        plain `name=description` textarea in the template can only hold a
        single string, so a list value is shown pre-joined with blank lines
        and the field is disabled — editing a multi-paragraph description
        happens via a new config submission, not this quick-curation form.
        """
        meta = entry.entity_version.metadata
        description = meta.get('description')
        description_is_list = isinstance(description, list)
        ctx = {
            'entry': entry,
            'meta': meta,
            'kind': kind,
            'status_choices': CatalogItem.Status.choices,
            'field_names': self.kind_map[kind]['fields'],
            'description_is_list': description_is_list,
            'description_display': '\n\n'.join(description) if description_is_list else description,
        }
        ctx.update(extra)
        return ctx

    def get(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        return render(request, 'catalog-item-edit.html', self._context(entry, kind))

    def post(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        new_status = request.POST.get('status', '').strip()
        if new_status not in VALID_STATUSES:
            return render(
                request, 'catalog-item-edit.html',
                self._context(entry, kind, error=f'Invalid status: {new_status}'),
                status=200,
            )

        fields = self.kind_map[kind]['fields']
        new_metadata = dict(entry.entity_version.metadata)
        for field in fields:
            # A multi-paragraph description (list[str], e.g. IFAC's ToolSchema) is
            # rendered disabled in the form — disabled inputs are never submitted,
            # so leave it untouched rather than reading the missing POST value as
            # an instruction to clear it to ''.
            if field == 'description' and isinstance(new_metadata.get('description'), list):
                continue
            val = request.POST.get(field, '').strip()
            if val:
                new_metadata[field] = val
            elif field in new_metadata:
                new_metadata[field] = val  # allow clearing optional fields

        with transaction.atomic():
            ev = entry.entity_version
            ev.metadata = new_metadata
            ev.save(update_fields=['metadata'])
            entry.status = new_status
            entry.note = request.POST.get('note', '').strip()
            entry.save(update_fields=['status', 'note'])

        detail_url_name = self.kind_map[kind]['detail_url_name']
        return redirect(reverse(detail_url_name, kwargs={'pk': entry.pk}))
