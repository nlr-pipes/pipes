from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetListView(TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None
        view_mode = self.request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        items = list(
            get_visible_catalog_items(user, 'catalog_dataset').select_related('entity_version')
        )

        all_formats = sorted(set(
            e.entity_version.metadata.get('data_format', '')
            for e in items
            if e.entity_version.metadata.get('data_format', '')
        ))

        total_count = len(items)

        if active_format:
            entries = [e for e in items if e.entity_version.metadata.get('data_format') == active_format]
        else:
            entries = items

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        context['entries'] = entries
        context['all_formats'] = all_formats
        context['active_format'] = active_format
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        return context
