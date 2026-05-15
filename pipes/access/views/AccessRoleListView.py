from django.views.generic import TemplateView

from pipes.project.views.ProjectContextMixin import ProjectContextMixin


class AccessRoleListView(ProjectContextMixin, TemplateView):
    template_name = "access-role-list.html"
