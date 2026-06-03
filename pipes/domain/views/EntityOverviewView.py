from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.family.models import FamilyValidator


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


def _nav_items_for_family(family):
    """Build nav_items list from FamilyValidator for the given family."""
    validator_entry = FamilyValidator.objects.filter(family=family).first()
    nav_items = []
    if validator_entry:
        for e in validator_entry.entities:
            nav_items.append({
                'family': family,
                'kind': e['kind'],
                'label': e['label'],
                'icon': e['icon'],
                'attrs': [
                    {'attr': a['attr'], 'label': a['label'], 'icon': a['icon']}
                    for a in e.get('attrs', [])
                ],
            })
    return nav_items


class EntityOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied
        ctx = {'entity': entity}
        ctx.update(_collaborators_context(request, entity))
        ctx['nav_items'] = _nav_items_for_family(entity.family)
        ctx['kind'] = entity.kind
        ctx['family'] = entity.family
        return render(request, 'entity-overview.html', ctx)
