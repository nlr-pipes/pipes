from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


def _collaborators_context(request, entity):
    ct = ContentType.objects.get_for_model(Entity)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({'user': ub.user, 'role': ub.role, 'group': None})

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'role', 'group'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user).distinct(),
        'is_admin': user_has_role_on_object(request.user, entity, min_level=4),
        'creator': entity.created_by,
    }


def _render_collaborators_partial(request, entity, error=None):
    ctx = _collaborators_context(request, entity)
    ctx['entity'] = entity
    ctx['error'] = error
    return render(request, 'partials/entity-collaborators.html', ctx)


class EntityAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        entity = get_object_or_404(Entity, pk=pk)
        if not user_has_role_on_object(request.user, entity, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        if not group_id:
            return _render_collaborators_partial(request, entity, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)

        ct = ContentType.objects.get_for_model(Entity)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=entity.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this entity.'
            return _render_collaborators_partial(request, entity, error=error)

        return _render_collaborators_partial(request, entity)
