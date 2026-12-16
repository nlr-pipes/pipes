from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from pipes.catalog.helpers.config_intake import DRAFT_PAGE_PARAM, configs_in_flight
from pipes.catalog.helpers.list_entries import (
    build_list_entries, paginate, parse_sort, sort_links,
)


class CatalogModelListView(LoginRequiredMixin, TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'
        q = self.request.GET.get('q', '').strip()

        sort, direction = parse_sort(self.request.GET)
        entries, all_types, total_count = build_list_entries(
            user, 'catalog_model', 'type', active_type, q, sort, direction)
        params = {'type': active_type or '', 'q': q, 'view': view_mode,
                  'sort': self.request.GET.get('sort', ''), 'dir': self.request.GET.get('dir', ''),
                  'page': self.request.GET.get('page', ''),
                  DRAFT_PAGE_PARAM: self.request.GET.get(DRAFT_PAGE_PARAM, '')}
        page = paginate(entries, params)

        context['entries'] = page['items']
        context['page'] = page
        context['sort'] = sort
        context['direction'] = direction
        context['sort_links'] = sort_links(params, sort, direction, ('name', 'type', 'version', 'public', 'created'))
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        context['is_admin'] = user.is_superuser
        context['is_public_view'] = not user.is_authenticated
        context['q'] = q
        if user.is_authenticated:
            context['configs_in_flight'], context['draft_page'] = configs_in_flight(user, 'catalog_model', params)
        else:
            context['configs_in_flight'], context['draft_page'] = [], None
        return context
