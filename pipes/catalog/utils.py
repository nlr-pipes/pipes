from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity


def get_visible_catalog_entries(user, kind):
    """Return CatalogEntry queryset visible to user for the given entity kind."""
    public_q = Q(entity__kind=kind, is_public=True)

    if not user.is_authenticated:
        return CatalogEntry.objects.filter(public_q)

    if user.is_superuser:
        return CatalogEntry.objects.filter(entity__kind=kind)

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    ct = ContentType.objects.get_for_model(Entity)
    direct_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    private_q = Q(entity__kind=kind, is_public=False) & (
        Q(entity__pk__in=direct_ids) | Q(entity__pk__in=group_ids)
    )
    return CatalogEntry.objects.filter(public_q | private_q).distinct()
