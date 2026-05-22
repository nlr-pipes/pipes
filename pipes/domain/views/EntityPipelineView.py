from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from .EntityContextMixin import EntityContextMixin


class EntityPipelineView(LoginRequiredMixin, EntityContextMixin, TemplateView):
    template_name = 'entity-pipeline.html'
