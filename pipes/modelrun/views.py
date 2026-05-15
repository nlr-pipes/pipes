from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectModelRunListView(ProjectContextMixin, TemplateView):
    template_name = "project-modelrun-list.html"
