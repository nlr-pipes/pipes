from django.views.generic import TemplateView


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
