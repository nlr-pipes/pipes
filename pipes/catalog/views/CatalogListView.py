from django.db.models import Count
from django.views.generic import TemplateView

from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import status_visible_items
from pipes.catalog.models import CatalogItem


class CatalogListView(TemplateView):
    """Lists catalogs visible to the viewer. Anonymous visitors see only
    public catalogs (enforced by get_visible_catalogs), rendered in a narrow,
    single-column layout with no sidebar — same convention as other public
    pages (e.g. pipes/docs). Authenticated users keep the existing fluid
    list/grid layout with search and catalog creation."""
    template_name = "catalog-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        is_public_view = not user.is_authenticated

        q = self.request.GET.get('q', '').strip()

        catalogs = list(
            get_visible_catalogs(user)
            .annotate(total_groups=Count('groups', distinct=True))
            .select_related('created_by')
        )

        # One grouped query for every catalog's item count. Same visibility set as the
        # Browse page (live copies plus status-only rows for RBAC-bound viewers), so the
        # number on a catalog card matches the Browse total for the same viewer.
        live_pks = status_visible_items(user).values('pk')
        counts = dict(
            CatalogItem.objects.filter(pk__in=live_pks)
            .values_list('catalog_id').annotate(n=Count('pk')).order_by()
        )
        if is_public_view:
            # An anonymous visitor only sees groups that hold a visible live item.
            group_counts = {}
            for catalog_id, group_id in (
                CatalogItem.objects.filter(pk__in=live_pks, group__isnull=False)
                .values_list('catalog_id', 'group_id').distinct()
            ):
                group_counts[catalog_id] = group_counts.get(catalog_id, 0) + 1
        for catalog in catalogs:
            catalog.total_items = counts.get(catalog.pk, 0)
            if is_public_view:
                catalog.total_groups = group_counts.get(catalog.pk, 0)

        if q:
            q_lower = q.lower()
            catalogs = [
                c for c in catalogs
                if q_lower in c.name.lower()
                or q_lower in (c.description or '').lower()
            ]

        context['catalogs'] = catalogs
        context['total_count'] = len(catalogs)
        context['q'] = q
        context['is_public_view'] = is_public_view
        if is_public_view:
            context['left_sidebar_hidden'] = True
            context['right_sidebar_hidden'] = True
        return context
