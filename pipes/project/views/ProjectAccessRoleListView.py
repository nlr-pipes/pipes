from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


class ProjectAccessRoleListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        ct = ContentType.objects.get_for_model(Entity)
        rows = []
        seen = set()

        # Direct bindings
        for b in UserResourceBinding.objects.filter(
            content_type=ct, object_id=entity.pk
        ).select_related('role', 'user', 'user__profile__organization'):
            key = (b.user_id, None)
            if key not in seen:
                seen.add(key)
                rows.append({
                    'user': b.user,
                    'access_path': 'Direct',
                    'group': None,
                    'role': b.role,
                })

        # Group bindings — all members of all bound groups
        group_bindings = list(
            GroupResourceBinding.objects.filter(content_type=ct, object_id=entity.pk)
            .select_related('group')
        )
        bound_group_ids = [gb.group_id for gb in group_bindings]
        group_map = {gb.group_id: gb.group for gb in group_bindings}

        for m in GroupMembership.objects.filter(
            group_id__in=bound_group_ids
        ).select_related('user', 'user__profile__organization', 'role', 'group'):
            key = (m.user_id, m.group_id)
            if key not in seen:
                seen.add(key)
                rows.append({
                    'user': m.user,
                    'access_path': m.group.name,
                    'group': m.group,
                    'role': m.role,
                })

        rows.sort(key=lambda r: (r['user'].email, r['access_path']))

        return render(request, 'project-access-roles.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'rows': rows,
        })
