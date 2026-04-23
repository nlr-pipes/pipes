from django.views.generic import TemplateView


class ProjectCoSimulationRunListView(TemplateView):
    template_name = "project-cosimulationrun-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
