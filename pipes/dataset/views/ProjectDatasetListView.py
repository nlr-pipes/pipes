from django.views.generic import TemplateView


class ProjectDatasetListView(TemplateView):
    template_name = "project-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
