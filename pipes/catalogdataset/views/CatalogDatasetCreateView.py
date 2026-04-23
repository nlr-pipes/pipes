from django.views.generic import TemplateView


class CatalogDatasetCreateView(TemplateView):
    template_name = "catalog-dataset-create.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
