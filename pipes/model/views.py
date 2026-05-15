from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectModelListView(ProjectContextMixin, TemplateView):
    template_name = "project-model-list.html"
