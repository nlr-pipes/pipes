from django.views.generic import TemplateView

from .ProjectContextMixin import ProjectContextMixin


class ProjectPipelineView(ProjectContextMixin, TemplateView):
    template_name = "project-pipeline.html"
