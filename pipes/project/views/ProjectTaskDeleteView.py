from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream


class ProjectTaskDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=3):
            raise PermissionDenied

        # IDOR guard: task must be downstream of this project
        task = get_object_or_404(
            downstream(project).filter(kind='task'),
            pk=kwargs['task_pk'],
        )

        name = task.current_version.metadata.get('name', task.name) if task.current_version else task.name

        with transaction.atomic():
            # Tasks are leaf nodes — no downstream children, just delete entity + its own relationships
            EntityRelationship.objects.filter(
                Q(source=task) | Q(target=task)
            ).delete()
            task.delete()

        messages.success(request, f'"{name}" deleted.')
        return redirect(reverse('project_task_list', kwargs={'pk': project.pk}))
