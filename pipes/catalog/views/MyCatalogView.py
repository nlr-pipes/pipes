from django.views.generic import TemplateView

from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import live_items, visible_masters
from pipes.family.helpers.section_family import CATALOG_DEFAULT_FAMILY, apply_section_family


def _with_display_names(items):
    """Set `display_name` (display_name, then name, then the entity name) on each
    item, so a copy with empty live metadata (`{}`, e.g. migrated) still has
    link text."""
    items = list(items)
    for item in items:
        meta = item.live_metadata or {}
        item.display_name = meta.get('display_name') or meta.get('name') or item.entity.name
    return items


class MyCatalogView(TemplateView):
    """Landing page. Stat-card counts are the masters the viewer can see (the same set the
    Inventory lists show); recents come from live copies only (ADR 0029 §10).
    Opening it makes GSC the active family (ADR 0011)."""
    template_name = "mycatalog.html"

    def get(self, request, *args, **kwargs):
        apply_section_family(request, CATALOG_DEFAULT_FAMILY)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        model_qs = live_items(user, 'catalog_model')
        dataset_qs = live_items(user, 'catalog_dataset')

        context['recent_catalog_models'] = _with_display_names(
            model_qs.select_related('entity', 'catalog').order_by('-updated_at', '-pk')[:5])
        context['recent_catalog_datasets'] = _with_display_names(
            dataset_qs.select_related('entity', 'catalog').order_by('-updated_at', '-pk')[:5])
        context['total_models'] = visible_masters(user, 'catalog_model').count()
        context['total_datasets'] = visible_masters(user, 'catalog_dataset').count()
        catalogs = get_visible_catalogs(user)
        context['total_catalogs'] = catalogs.count()
        context['recent_catalogs'] = list(catalogs.order_by('-updated_at', '-pk')[:5])
        return context
