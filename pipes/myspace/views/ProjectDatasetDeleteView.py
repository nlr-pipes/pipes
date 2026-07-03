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


class ProjectDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=4):
            raise PermissionDenied

        dataset = get_object_or_404(
            downstream(project).filter(kind='dataset'),
            pk=kwargs['ds_pk'],
        )
        name = dataset.current_version.metadata.get('name', dataset.name) if dataset.current_version else dataset.name

        with transaction.atomic():
            descendants = downstream(dataset)
            all_ids = list(descendants.values_list('pk', flat=True)) + [dataset.pk]
            EntityRelationship.objects.filter(
                Q(source_id__in=all_ids) | Q(target_id__in=all_ids)
            ).delete()
            Entity.objects.filter(pk__in=all_ids).delete()

        messages.success(request, f'"{name}" deleted.')
        return redirect(reverse('project_dataset_list', kwargs={'pk': project.pk}))
