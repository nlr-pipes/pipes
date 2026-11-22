from django.views.generic import TemplateView

from pipes.catalog.helpers.visibility import live_items


class MyCatalogView(TemplateView):
    """Landing page. Counts and recents come from live copies only (ADR 0029 §10)."""
    template_name = "mycatalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        model_qs = live_items(user, 'catalog_model')
        dataset_qs = live_items(user, 'catalog_dataset')

        context['recent_catalog_models'] = (
            model_qs.select_related('entity', 'catalog').order_by('-created_at', '-pk')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity', 'catalog').order_by('-created_at', '-pk')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context
