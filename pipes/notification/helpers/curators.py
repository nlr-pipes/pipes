"""Curators of one resource: the single lookup every notification shares (ADR 0042)."""
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import GroupMembership, GroupResourceBinding


def curators_for_resource(resource):
    """Return the list of distinct Users holding the Curator role via a
    GroupResourceBinding on `resource`, mirroring the
    GroupResourceBinding -> GroupMembership.filter(role__name='Curator')
    pattern used throughout pipes/catalog/helpers/utils.py."""
    ct = ContentType.objects.get_for_model(type(resource))
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk
    ).values_list('group_id', flat=True)
    # A deactivated account is never emailed.
    memberships = GroupMembership.objects.filter(
        group_id__in=group_ids, role__name='Curator', user__is_active=True,
    ).select_related('user')
    seen = {}
    for m in memberships:
        seen[m.user_id] = m.user
    return list(seen.values())
