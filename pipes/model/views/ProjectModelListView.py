from django.views.generic import TemplateView


class ProjectModelListView(TemplateView):
    template_name = "project-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
