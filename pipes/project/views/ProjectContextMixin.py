from pipes.project.models import Project


class ProjectContextMixin:
    def get_project(self):
        project_id = self.request.GET.get('k')
        if not project_id:
            return None
        try:
            return Project.objects.get(pk=project_id)
        except Project.DoesNotExist:
            return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['project'] = self.get_project()
        return context
