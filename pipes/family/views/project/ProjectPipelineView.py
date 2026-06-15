from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class ProjectPipelineView(LoginRequiredMixin, TemplateView):
    template_name = 'project/project-pipeline.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        entity = get_object_or_404(Entity, pk=self.kwargs['pk'])

        if not self.request.user.is_superuser and not user_has_role_on_object(
            self.request.user, entity, min_level=1
        ):
            raise PermissionDenied

        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{entity.name} — Pipeline",
                family=entity.family,
                anchor=entity,
                view='pipeline',
                created_by=self.request.user,
            )

        context['entity'] = entity
        context['diagram'] = diagram
        return context
