from django.views.generic import TemplateView

from pipes.catalog.helpers.utils import get_visible_catalog_items


class MyCatalogView(TemplateView):
    template_name = "mycatalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        is_admin = user.is_superuser
        curated_only = not is_admin
        require_approved_public = not user.is_authenticated

        model_qs = get_visible_catalog_items(
            user, 'catalog_model', curated_only=curated_only, require_approved_public=require_approved_public,
        )
        dataset_qs = get_visible_catalog_items(
            user, 'catalog_dataset', curated_only=curated_only, require_approved_public=require_approved_public,
        )

        context['recent_catalog_models'] = (
            model_qs.select_related('entity_version').order_by('-created_at')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity_version').order_by('-created_at')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context
