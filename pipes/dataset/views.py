from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectDatasetListView(ProjectContextMixin, TemplateView):
    template_name = "project-dataset-list.html"
