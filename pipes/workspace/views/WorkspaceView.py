from django.views.generic import TemplateView
from pipes.documentation.models import SideDoc


class WorkspaceView(TemplateView):
    template_name = "workspace.html"
    doc_page_slug = "workspace"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["doc_page"] = self.get_documentation(self.doc_page_slug)
        return context

    def get_documentation(self, page_slug):
        return SideDoc.objects.live().filter(slug=page_slug).first()
