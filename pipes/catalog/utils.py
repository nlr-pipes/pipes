from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import Catalog, CatalogItem


def get_visible_catalog_items(user, kind):
    """Return CatalogItem queryset visible to user for the given entity kind.

    Visibility rules (OR):
      1. Item belongs to a Catalog with is_public=True
      2. User has a UserResourceBinding on any Catalog containing the item
      3. User has a GroupResourceBinding (via group membership) on any Catalog containing the item
      4. User has a direct UserResourceBinding on the underlying Entity (publisher auto-binding)
      5. User is a superuser (sees everything)
    """
    base_qs = CatalogItem.objects.filter(entity__kind=kind)

    if not user.is_authenticated:
        # Anonymous users: only items in public catalogs
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    from pipes.domain.models import Entity

    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_entity = ContentType.objects.get_for_model(Entity)

    # Catalogs the user can access directly via UserResourceBinding
    direct_catalog_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct_catalog,
    ).values_list('object_id', flat=True)

    # Catalogs the user can access via group membership (GroupResourceBinding)
    group_catalog_ids = GroupResourceBinding.objects.filter(
        content_type=ct_catalog,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    # Direct UserResourceBinding on the underlying Entity itself (publisher auto-binding)
    direct_entity_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct_entity,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__is_public=True) |
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()


def get_visible_catalog_entries(user, kind):
    """Compatibility shim — delegates to get_visible_catalog_items.

    Views still reference this name; Task 3 will rename the call sites.
    """
    return get_visible_catalog_items(user, kind)
