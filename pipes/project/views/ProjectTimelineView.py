from django.views.generic import TemplateView

from .ProjectContextMixin import ProjectContextMixin


class ProjectTimelineView(ProjectContextMixin, TemplateView):
    template_name = "project-timeline.html"
