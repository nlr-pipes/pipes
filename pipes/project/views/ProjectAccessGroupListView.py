from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


class ProjectAccessGroupListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        ct = ContentType.objects.get_for_model(Entity)
        group_bindings = list(
            GroupResourceBinding.objects.filter(content_type=ct, object_id=entity.pk)
            .select_related('group')
            .order_by('group__name')
        )

        bound_group_ids = [gb.group_id for gb in group_bindings]
        memberships_by_group = {}
        for m in GroupMembership.objects.filter(
            group_id__in=bound_group_ids
        ).select_related('user', 'user__profile__organization', 'role').order_by('user__email'):
            memberships_by_group.setdefault(m.group_id, []).append(m)

        groups = [
            {
                'group': gb.group,
                'members': memberships_by_group.get(gb.group_id, []),
            }
            for gb in group_bindings
        ]

        return render(request, 'project-access-groups.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'groups': groups,
        })
