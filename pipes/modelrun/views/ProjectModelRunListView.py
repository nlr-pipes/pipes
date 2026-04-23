from django.views.generic import TemplateView


class ProjectModelRunListView(TemplateView):
    template_name = "project-modelrun-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
