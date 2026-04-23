from django.views.generic import TemplateView


class ProjectTaskListView(TemplateView):
    template_name = "project-task-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
