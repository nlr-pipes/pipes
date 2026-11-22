from django.http import Http404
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
            items = CatalogItem.objects.select_related('entity')
            item = items.filter(pk=pk, catalog_id=catalog_pk).first()
            if item is None:
                # The old shared item kept its pk only for the first catalog it
                # was in; every other catalog's copy has its own pk. Find the
                # copy of the same entity in the catalog the link names.
                entity_id = (CatalogItem.objects.filter(pk=pk)
                             .values_list('entity_id', flat=True).first())
                item = get_object_or_404(
                    items, catalog_id=catalog_pk, entity_id=entity_id) if entity_id else None
                if item is None:
                    raise Http404
            kind, pk = item.entity.kind, item.pk
        return reverse(DETAIL_URL_NAMES[kind], kwargs={'pk': pk})
