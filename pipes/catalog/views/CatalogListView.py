from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalogs


class CatalogListView(LoginRequiredMixin, TemplateView):
    template_name = "catalog-catalog-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        catalogs = list(
            get_visible_catalogs(user)
            .annotate(total_items=Count('items', distinct=True), total_groups=Count('groups', distinct=True))
            .select_related('created_by')
        )

        context['catalogs'] = catalogs
        context['total_count'] = len(catalogs)
        context['view_mode'] = view_mode
        return context
