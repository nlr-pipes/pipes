from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View

from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.utils import user_can_curate

VALID_STATUSES = {s.value for s in CatalogCurationItem.Status}


class CatalogItemCurateView(LoginRequiredMixin, View):
    """Catalog-scoped curation: change a CatalogItem's curation status within
    one specific catalog. Access requires the exact-match Curator permission
    (`user_can_curate`) — never satisfied by Admin alone (see ADR 0020 §1/§3).

    Catalog-agnostic metadata editing is a separate concern handled by
    CatalogItemEditView.
    """

    def _resolve(self, request, catalog_pk, pk):
        catalog = get_object_or_404(Catalog, pk=catalog_pk)
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity', 'entity_version'),
            pk=pk, catalogs__pk=catalog_pk,
        )
        if not user_can_curate(request.user, catalog):
            raise PermissionDenied
        curation_item, _ = CatalogCurationItem.objects.get_or_create(
            catalog=catalog, item=item, defaults={'status': item.status},
        )
        return catalog, item, curation_item

    def _context(self, catalog, item, curation_item, **extra):
        ctx = {
            'catalog': catalog,
            'item': item,
            'meta': item.entity_version.metadata,
            'curation_item': curation_item,
            'status_choices': CatalogCurationItem.Status.choices,
        }
        ctx.update(extra)
        return ctx

    def get(self, request, catalog_pk, pk, *args, **kwargs):
        catalog, item, curation_item = self._resolve(request, catalog_pk, pk)
        return render(request, 'catalog-item-curate.html', self._context(catalog, item, curation_item))

    def post(self, request, catalog_pk, pk, *args, **kwargs):
        catalog, item, curation_item = self._resolve(request, catalog_pk, pk)
        new_status = request.POST.get('status', '').strip()
        if new_status not in VALID_STATUSES:
            return render(
                request, 'catalog-item-curate.html',
                self._context(catalog, item, curation_item, error=f'Invalid status: {new_status}'),
                status=200,
            )

        curation_item.status = new_status
        curation_item.note = request.POST.get('note', '').strip()
        curation_item.curated_by = request.user
        curation_item.curated_at = timezone.now()
        curation_item.save(update_fields=['status', 'note', 'curated_by', 'curated_at'])

        return redirect(reverse('catalog_curation', kwargs={'pk': catalog.pk}))
