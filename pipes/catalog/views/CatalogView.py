from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_entries


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = get_visible_catalog_entries(user, 'catalog_model')
        dataset_qs = get_visible_catalog_entries(user, 'catalog_dataset')

        context['recent_catalog_models'] = (
            model_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context
