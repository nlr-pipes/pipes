from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_entries


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None

        qs = get_visible_entries(user, 'catalog_model').select_related('entity_version')

        all_types = sorted(set(
            entry.entity_version.metadata.get('type', '')
            for entry in qs
            if entry.entity_version.metadata.get('type', '')
        ))

        total_count = qs.count()

        if active_type:
            entries = [e for e in qs if e.entity_version.metadata.get('type') == active_type]
        else:
            entries = list(qs)

        entries.sort(key=lambda e: (e.entity_version.metadata.get('name') or '').lower())

        context['entries'] = entries
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        return context
