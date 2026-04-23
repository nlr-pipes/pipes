from django.views.generic import TemplateView


class CatalogModelCreateView(TemplateView):
    template_name = "catalog-model-create.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
