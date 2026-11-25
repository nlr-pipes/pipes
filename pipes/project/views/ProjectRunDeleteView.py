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


class ProjectRunDeleteView(LoginRequiredMixin, View):

    def post(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        run = get_object_or_404(
            downstream(entity).filter(kind='project_run'),
            pk=kwargs['run_pk'],
        )
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=5):
            raise PermissionDenied

        name = run.current_version.metadata.get('name', run.name) if run.current_version else run.name

        with transaction.atomic():
            descendants = downstream(run)
            all_ids = list(descendants.values_list('pk', flat=True)) + [run.pk]
            EntityRelationship.objects.filter(
                Q(source_id__in=all_ids) | Q(target_id__in=all_ids)
            ).delete()
            Entity.objects.filter(pk__in=all_ids).delete()

        messages.success(request, f'"{name}" and all its downstream entities have been deleted.')
        return redirect(reverse('project_run_list', kwargs={'pk': entity.pk}))
