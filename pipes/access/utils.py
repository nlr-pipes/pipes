from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, GroupResourceBinding, UserResourceBinding


def get_user_role_on_object(user, obj):
    """Return the highest AccessRole the user has on obj, or None."""
    if not getattr(user, 'pk', None):
        return None
    ct = ContentType.objects.get_for_model(obj)

    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=obj.pk
    ).select_related('role').first()

    group_roles = (
        GroupResourceBinding.objects.filter(
            content_type=ct,
            object_id=obj.pk,
            group__users=user,
        )
        .select_related('role')
        .values_list('role__level', 'role__name', 'role__id')
    )

    candidates = []
    if direct:
        candidates.append(direct.role)
    for level, name, pk in group_roles:
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def user_has_role_on_object(user, obj, min_level):
    """Return True if the user's effective role level on obj >= min_level."""
    role = get_user_role_on_object(user, obj)
    return role is not None and role.level >= min_level
