from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectPhaseListView(ProjectContextMixin, TemplateView):
    template_name = "project-phase-list.html"
