from django.views.generic import TemplateView


class ProjectAccessRoleListView(TemplateView):
    template_name = "project-access-role-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
