from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectTeamListView(ProjectContextMixin, TemplateView):
    template_name = "project-team-list.html"
