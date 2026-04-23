from django.views.generic import ListView


class ProjectListView(ListView):
    template_name = 'project-list.html'
    context_object_name = 'projects'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context

    def get_queryset(self):
        # Replace with actual queryset logic
        return []  # Example: return Project.objects.all()
