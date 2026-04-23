from django.views.generic import ListView


class MilestoneListView(ListView):
    template_name = 'milestone-list.html'
    context_object_name = 'projects'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context

    def get_queryset(self):
        # Replace with actual queryset logic
        return []  # Example: return ProjectMilestone.objects.all()
