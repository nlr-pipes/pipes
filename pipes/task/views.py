from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectTaskListView(ProjectContextMixin, TemplateView):
    template_name = "project-task-list.html"
