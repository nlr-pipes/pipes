from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class ProjectHandoffListView(ProjectContextMixin, TemplateView):
    template_name = "project-handoff-list.html"
