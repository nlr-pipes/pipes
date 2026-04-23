from django.views.generic import TemplateView


class ProjectHandoffListView(TemplateView):
    template_name = "project-handoff-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context
