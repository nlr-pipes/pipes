from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import RedirectView

from pipes.catalog.models import CatalogItem

DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}


class CatalogLegacyRedirectView(RedirectView):
    """Permanent redirect from the retired Edit and Curate URLs to the catalog
    item page (ADR 0029 §9). Edit URLs carry the kind in the route. Curate
    URLs carry the catalog, so the item's kind is read from the item row."""

    permanent = True
    query_string = False

    def get_redirect_url(self, *args, pk, kind=None, catalog_pk=None, **kwargs):
        if kind is None:
            item = get_object_or_404(
                CatalogItem.objects.select_related('entity'), pk=pk, catalog_id=catalog_pk)
            kind = item.entity.kind
        return reverse(DETAIL_URL_NAMES[kind], kwargs={'pk': pk})
