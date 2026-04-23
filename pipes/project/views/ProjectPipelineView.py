from django.views.generic import TemplateView


class ProjectPipelineView(TemplateView):
    template_name = "project-pipeline.html"
