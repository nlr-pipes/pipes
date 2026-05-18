from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, GroupMembership, UserResourceBinding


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
    """Return the user's role level in the group, or 0 if not a member."""
    if not getattr(user, 'pk', None):
        return 0
    membership = GroupMembership.objects.filter(
        user=user, group=group
    ).select_related('role').first()
    return membership.role.level if membership else 0
