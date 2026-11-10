from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View

from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.helpers.public_approval_email import send_public_approval_email
from pipes.catalog.helpers.utils import (
    build_catalog_item_record_info, get_user_role_on_catalog_item, user_can_curate, user_can_curate_group,
    user_can_curate_ungrouped,
)
from pipes.family.helpers.metadata_form import (
    apply_metadata_form_submission, build_metadata_form_fields, validate_required_non_empty_fields,
)
from pipes.family.common.validators import BaseValidator
from pipes.family.utils import get_catalog_schema_class

VALID_STATUSES = {s.value for s in CatalogCurationItem.Status}


class CatalogItemCurateView(LoginRequiredMixin, View):
    """Catalog-scoped curation: change a CatalogItem's curation status/note
    AND its metadata, within one specific catalog. Access requires an
    exact-match Curator permission at one of three scopes — catalog-wide, the
    item's own CatalogGroup within this catalog, or (for an item in no
    CatalogGroup) the catalog's CatalogUngroupedScope row — never satisfied by
    Admin alone (ADR 0021).

    Metadata editing here uses the same schema-driven form as
    CatalogItemEditView (pipes/family/common/metadata_form.py) — a curator
    can correct descriptive fields while reviewing an item, in the same save
    as the status/note change, rather than needing separate Admin access to
    CatalogItemEditView.
    """

    def _can_curate_item(self, user, catalog, item):
        if user_can_curate(user, catalog):
            return True
        item_groups = list(item.catalog_groups.filter(catalog=catalog))
        if item_groups:
            return any(user_can_curate_group(user, cg) for cg in item_groups)
        return user_can_curate_ungrouped(user, catalog)

    def _resolve(self, request, catalog_pk, pk):
        catalog = get_object_or_404(Catalog, pk=catalog_pk)
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity', 'entity_version', 'entity_version__updated_by'),
            pk=pk, catalogs__pk=catalog_pk,
        )
        if not self._can_curate_item(request.user, catalog, item):
            raise PermissionDenied
        curation_item, _ = CatalogCurationItem.objects.get_or_create(catalog=catalog, item=item)
        return catalog, item, curation_item

    def _context(self, request, catalog, item, curation_item, **extra):
        meta = item.entity_version.metadata
        schema_class = get_catalog_schema_class(item.entity.family, item.entity.kind)
        form_fields = build_metadata_form_fields(meta, schema_class) if schema_class else {'identity': [], 'fields': []}
        role = get_user_role_on_catalog_item(request.user, item)
        config_url_name = (
            'mycatalog_model_config_record_update' if item.entity.kind == 'catalog_model'
            else 'mycatalog_dataset_config_record_update'
        )
        source_configs = item.entity.configs.filter(context_kind=item.entity.kind).order_by('-created_at')
        record_info = build_catalog_item_record_info(
            item, source_configs, config_url_name=config_url_name, user=request.user,
        )
        ctx = {
            'catalog': catalog,
            'item': item,
            'meta': meta,
            'curation_item': curation_item,
            'status_choices': CatalogCurationItem.Status.choices,
            'identity_fields': form_fields['identity'],
            'metadata_fields': form_fields['fields'],
            'is_admin': request.user.is_superuser or (role is not None and role.level >= 5),
            'record_info': record_info,
        }
        ctx.update(extra)
        return ctx

    def get(self, request, catalog_pk, pk, *args, **kwargs):
        catalog, item, curation_item = self._resolve(request, catalog_pk, pk)
        return render(request, 'catalog-item-curate.html', self._context(request, catalog, item, curation_item))

    def post(self, request, catalog_pk, pk, *args, **kwargs):
        catalog, item, curation_item = self._resolve(request, catalog_pk, pk)

        new_status = request.POST.get('status', '').strip()
        if new_status not in VALID_STATUSES:
            return render(
                request, 'catalog-item-curate.html',
                self._context(request, catalog, item, curation_item, error=f'Invalid status: {new_status}'),
                status=200,
            )

        approved_public_requested = request.POST.get('approved_public') == '1'
        if approved_public_requested and request.POST.get('agree_publication_disclaimer') != '1':
            return render(
                request, 'catalog-item-curate.html',
                self._context(
                    request, catalog, item, curation_item,
                    error='You must agree to the Publication Disclaimer before approving for public.',
                ),
                status=200,
            )
        approved_public = approved_public_requested and new_status == CatalogCurationItem.Status.CURATED

        schema_class = get_catalog_schema_class(item.entity.family, item.entity.kind)
        if schema_class is not None:
            ev = item.entity_version
            new_metadata = apply_metadata_form_submission(ev.metadata, schema_class, request.POST)
            edit_validator_class = type('_CatalogItemCurateValidator', (BaseValidator,), {'SCHEMA_CLASS': schema_class})
            validator = edit_validator_class(new_metadata)
            non_empty_errors = validate_required_non_empty_fields(new_metadata, schema_class)
            if not validator.validate() or non_empty_errors:
                errors = validator.errors + non_empty_errors
                return render(
                    request, 'catalog-item-curate.html',
                    self._context(request, catalog, item, curation_item, error='; '.join(errors)),
                    status=200,
                )
            ev.metadata = new_metadata
            ev.updated_by = request.user
            ev.save(update_fields=['metadata', 'updated_at', 'updated_by'])

        curation_item.status = new_status
        curation_item.note = request.POST.get('note', '').strip()
        curation_item.curated_by = request.user
        curation_item.curated_at = timezone.now()
        curation_item.save(update_fields=['status', 'note', 'curated_by', 'curated_at'])

        # approved_public is global to the item (CatalogItem.approved_public,
        # not per-catalog, see ADR 0023 addendum) — this catalog's curate
        # flow is still the only place that can set or clear it. Status
        # reverting away from 'curated' *in this catalog* clears it, same
        # trigger point as before, just writing to the new location; staying
        # 'curated' here without requesting approval leaves an existing
        # approved_public (possibly set via another catalog's curator) alone
        # rather than silently clearing it.
        item_update_fields = []
        if new_status != CatalogCurationItem.Status.CURATED:
            if item.approved_public:
                item.approved_public = False
                item.published_by = None
                item.published_at = None
                item_update_fields = ['approved_public', 'published_by', 'published_at']
        elif approved_public:
            item.approved_public = True
            item.published_by = request.user
            item.published_at = timezone.now()
            item_update_fields = ['approved_public', 'published_by', 'published_at']
        if item_update_fields:
            item.save(update_fields=item_update_fields)

        if approved_public:
            send_public_approval_email(request, catalog, item, curation_item)
            messages.success(request, 'Your changes were saved and the item was approved for public.')
            return redirect(reverse('catalog_detail', kwargs={'pk': catalog.pk}))

        messages.success(request, 'Your changes were saved successfully.')
        return redirect(reverse('catalog_item_curate', kwargs={'catalog_pk': catalog.pk, 'pk': item.pk}))
