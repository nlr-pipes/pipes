from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectRunDetailView(LoginRequiredMixin, TemplateView):
    template_name = 'project/project-run-detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        project = get_object_or_404(Entity, pk=self.kwargs['project_pk'])

        if not self.request.user.is_superuser and not user_has_role_on_object(
            self.request.user, project, min_level=1
        ):
            raise PermissionDenied

        run = get_object_or_404(
            downstream(project).filter(kind='project_run'),
            pk=self.kwargs['run_pk'],
        )

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=self.request.user,
            )

        context['entity'] = project
        context['run_entity'] = run
        context['diagram'] = diagram
        return context
