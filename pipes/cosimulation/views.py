from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectCoSimulationListView(ProjectContextMixin, TemplateView):
    template_name = "project-cosimulation-list.html"
