from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectCoSimulationRunListView(ProjectContextMixin, TemplateView):
    template_name = "project-cosimulationrun-list.html"
