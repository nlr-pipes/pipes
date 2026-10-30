from django.contrib.contenttypes.models import ContentType
from django.shortcuts import render

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding


def get_user_role_on_object(user, obj):
    if not getattr(user, 'pk', None):
        return None
    ct = ContentType.objects.get_for_model(obj)

    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=obj.pk
    ).select_related('role').first()

    group_roles = GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct,
        group__resource_bindings__object_id=obj.pk,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk')

    candidates = []
    if direct:
        candidates.append(direct.role)
    for level, name, pk in group_roles:
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def user_has_role_on_object(user, obj, min_level):
    role = get_user_role_on_object(user, obj)
    return role is not None and role.level >= min_level


def user_level_in_group(user, group):
    """Return the user's role level in the group, or 0 if not a member.

    Superusers get an implicit Admin (level 5) on every group, regardless
    of membership — mirrors the "superuser sees/manages everything" rule
    applied elsewhere (e.g. catalogs in AccessRoleListView).
    """
    if not getattr(user, 'pk', None):
        return 0
    if getattr(user, 'is_superuser', False):
        return 5
    membership = GroupMembership.objects.filter(
        user=user, group=group
    ).select_related('role').first()
    return membership.role.level if membership else 0


def collaborators_context(request, resource, add_url_name=None, revoke_url_name=None, revoke_url_prefix_args=None, add_url_prefix_args=None):
    """Return template context dict for the collaborators panel on any resource."""
    from django.urls import reverse
    ct = ContentType.objects.get_for_model(resource)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    # UserResourceBinding rows are internal auto-bindings (e.g. creator gets Admin on save).
    # They are not displayed — all user-visible access goes through group memberships.

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'user__profile__organization', 'role', 'group'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['group'].name if r['group'] else '', r['user'].email))

    ctx = {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user).distinct(),
        'is_admin': request.user.is_superuser or user_has_role_on_object(request.user, resource, min_level=5),
        'creator': getattr(resource, 'created_by', None),
        'resource': resource,
    }
    if add_url_name:
        add_prefix = list(add_url_prefix_args) if add_url_prefix_args else []
        ctx['collab_add_url'] = reverse(add_url_name, args=add_prefix + [resource.pk])
    if revoke_url_name:
        ctx['revoke_url_name'] = revoke_url_name
        prefix = list(revoke_url_prefix_args) if revoke_url_prefix_args else []
        for gb in group_bindings:
            gb.revoke_url = reverse(revoke_url_name, args=prefix + [resource.pk, gb.group_id])
    return ctx


def last_admin_check(resource, exclude_grb_pk=None):
    """Return True if at least one Admin binding (level >= 5) would remain after exclusion."""
    ct = ContentType.objects.get_for_model(resource)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk, role__level__gte=5
    ).exists():
        return True

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=resource.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=5,
        group__resource_bindings__in=grb_qs,
    ).exists()


def mirror_group_binding_add(group, resources):
    """Create a GroupResourceBinding for `group` on each of `resources`, if not already present."""
    for resource in resources:
        ct = ContentType.objects.get_for_model(resource)
        GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=resource.pk,
        )


def mirror_group_binding_revoke(group, resources):
    """Delete the GroupResourceBinding for `group` on each of `resources`, if present."""
    for resource in resources:
        ct = ContentType.objects.get_for_model(resource)
        GroupResourceBinding.objects.filter(
            group=group, content_type=ct, object_id=resource.pk,
        ).delete()


def render_collaborators_partial(request, resource, add_url_name, revoke_url_name, error=None, revoke_url_prefix_args=None, add_url_prefix_args=None):
    import json as _json
    ctx = collaborators_context(
        request, resource, add_url_name, revoke_url_name,
        revoke_url_prefix_args=revoke_url_prefix_args,
        add_url_prefix_args=add_url_prefix_args,
    )
    ctx['error'] = error
    response = render(request, 'partials/collaborators.html', ctx)
    if not error:
        response['HX-Trigger'] = _json.dumps({'collaboratorGranted': True})
    return response
