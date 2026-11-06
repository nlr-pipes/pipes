from django.db.models import Count, F, Q
from django.views.generic import TemplateView

from pipes.catalog.models import CatalogCurationItem
from pipes.catalog.helpers.utils import get_visible_catalogs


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

        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        q = self.request.GET.get('q', '').strip()

        base_qs = get_visible_catalogs(user)
        if is_public_view:
            # An anonymous visitor can only ever see curated-AND-approved_public
            # items (ADR 0023/0025) — the stats shown alongside each catalog
            # must reflect that, not every item/group ever added to it
            # (drafts, uncurated items, and curated-but-not-yet-approved items
            # are invisible to this viewer and must not inflate the count).
            # approved_public is global to the item (CatalogItem.approved_public,
            # not per-catalog), but curation status still is, so the status half
            # of this filter must stay scoped to *this* catalog specifically —
            # an item can belong to (and be curated differently in) more than
            # one catalog.
            approved_public_filter = Q(
                items__curation_entries__catalog=F('pk'),
                items__curation_entries__status=CatalogCurationItem.Status.CURATED,
                items__approved_public=True,
            )
            approved_public_group_filter = Q(
                groups__items__curation_entries__catalog=F('pk'),
                groups__items__curation_entries__status=CatalogCurationItem.Status.CURATED,
                groups__items__approved_public=True,
            )
            catalogs = list(
                base_qs
                .annotate(
                    total_items=Count('items', filter=approved_public_filter, distinct=True),
                    total_groups=Count('groups', filter=approved_public_group_filter, distinct=True),
                )
                .select_related('created_by')
            )
        else:
            catalogs = list(
                base_qs
                .annotate(total_items=Count('items', distinct=True), total_groups=Count('groups', distinct=True))
                .select_related('created_by')
            )

        if q:
            q_lower = q.lower()
            catalogs = [
                c for c in catalogs
                if q_lower in c.name.lower()
                or q_lower in (c.description or '').lower()
            ]

        context['catalogs'] = catalogs
        context['total_count'] = len(catalogs)
        context['view_mode'] = view_mode
        context['q'] = q
        context['is_public_view'] = is_public_view
        if is_public_view:
            context['left_sidebar_hidden'] = True
            context['right_sidebar_hidden'] = True
        return context
