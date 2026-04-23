from django.views.generic import TemplateView


class CatalogsView(TemplateView):
    template_name = "catalogs.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
