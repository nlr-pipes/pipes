from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.utils import get_user_role_on_catalog_item, get_visible_catalog_items
from pipes.family.helpers.metadata_form import (
    apply_metadata_form_submission, build_metadata_form_fields, validate_required_non_empty_fields,
)
from pipes.family.common.validators import BaseValidator
from pipes.family.utils import get_catalog_schema_class

DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}


class CatalogItemEditView(LoginRequiredMixin, View):
    """Admin-only edit page for a CatalogItem — updates EntityVersion.metadata
    in-place. Catalog-agnostic: an entity's metadata is the same regardless of
    which catalogs reference it. Curation status is per-catalog and lives on
    CatalogItemCurateView instead (see ADR 0020).

    Schema-driven: the editable field list, widgets, and nested grouping are
    derived at request time from whichever Pydantic schema class validates
    this item's kind for its own family (`get_catalog_schema_class`, the same
    resolution the detail page uses) — see
    `pipes/family/common/metadata_form.py`. A field added to any family's
    catalog schema becomes editable automatically; nothing here is keyed on a
    field or family name. See ADR 0012.
    """

    def _resolve(self, request, pk, kind):
        qs = get_visible_catalog_items(request.user, kind, curated_only=False)
        entry = get_object_or_404(
            qs.select_related('entity', 'entity_version', 'created_by', 'entity_version__updated_by')
            .prefetch_related('catalog_groups', 'catalogs'),
            pk=pk,
        )
        if not request.user.is_superuser:
            role = get_user_role_on_catalog_item(request.user, entry)
            if role is None or role.level < 5:
                raise PermissionDenied
        return entry

    def _context(self, entry, kind, **extra):
        meta = entry.entity_version.metadata
        schema_class = get_catalog_schema_class(entry.entity.family, kind)
        form_fields = build_metadata_form_fields(meta, schema_class) if schema_class else {'identity': [], 'fields': []}
        ctx = {
            'entry': entry,
            'meta': meta,
            'kind': kind,
            'identity_fields': form_fields['identity'],
            'metadata_fields': form_fields['fields'],
        }
        ctx.update(extra)
        return ctx

    def get(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        return render(request, 'catalog-item-edit.html', self._context(entry, kind))

    def post(self, request, pk, kind, *args, **kwargs):
        entry = self._resolve(request, pk, kind)
        schema_class = get_catalog_schema_class(entry.entity.family, kind)
        current_meta = entry.entity_version.metadata
        if schema_class is None:
            # No schema resolvable for this entity's family (unregistered
            # family, or the Family/FamilyKind rows haven't been synced yet —
            # see `sync_families`). Metadata editing can't be done safely
            # without a schema to validate against.
            return render(
                request, 'catalog-item-edit.html',
                self._context(entry, kind, error=(
                    f"No schema is registered for family '{entry.entity.family}'. "
                    'Metadata cannot be edited until the family is synced '
                    '(run the sync_families management command).'
                )),
                status=200,
            )

        new_metadata = apply_metadata_form_submission(current_meta, schema_class, request.POST)
        # Re-validate before saving — the previous hand-written field list
        # wrote straight into metadata with no schema check at all. Reuses
        # the same BaseValidator every other kind validates through, so
        # errors are formatted exactly like everywhere else in the app.
        edit_validator_class = type('_CatalogItemEditValidator', (BaseValidator,), {'SCHEMA_CLASS': schema_class})
        validator = edit_validator_class(new_metadata)
        non_empty_errors = validate_required_non_empty_fields(new_metadata, schema_class)
        if not validator.validate() or non_empty_errors:
            errors = validator.errors + non_empty_errors
            return render(
                request, 'catalog-item-edit.html',
                self._context(entry, kind, error='; '.join(errors)),
                status=200,
            )

        ev = entry.entity_version
        ev.metadata = new_metadata
        ev.updated_by = request.user
        ev.save(update_fields=['metadata', 'updated_at', 'updated_by'])

        return redirect(reverse(DETAIL_URL_NAMES[kind], kwargs={'pk': entry.pk}))
