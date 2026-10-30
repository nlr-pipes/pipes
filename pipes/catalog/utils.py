from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity


def get_visible_catalog_items(user, kind, curated_only=True, catalog=None):
    """Return CatalogItem queryset visible to user for the given entity kind.

    Visibility rules (OR):
      1. Item belongs to a Catalog with is_public=True
      2. User has a UserResourceBinding on any Catalog containing the item
      3. User has a GroupResourceBinding (via group membership) on any Catalog containing the item
      4. User has a direct UserResourceBinding on the underlying Entity (publisher auto-binding)
      5. User has a GroupResourceBinding (via group membership) on the underlying Entity
      6. User is a superuser (sees everything)

    If curated_only=True (default), further filters to items curated via
    CatalogCurationItem — curation status is per-catalog, not a single global
    value on CatalogItem (see ADR 0020). Pass catalog=<Catalog> to require the
    item be curated specifically in that catalog; omit it for the
    catalog-agnostic OR-across-catalogs rule (curated in at least one catalog
    the item belongs to), used by pages with no single catalog in context.
    Pass curated_only=False to include uncurated and in_curation items (admin use).
    """
    from pipes.catalog.models import CatalogCurationItem
    base_qs = CatalogItem.objects.filter(entity__kind=kind)
    if curated_only:
        if catalog is not None:
            base_qs = base_qs.filter(
                curation_entries__catalog=catalog,
                curation_entries__status=CatalogCurationItem.Status.CURATED,
            )
        else:
            # An item with no Catalog membership has no CatalogCurationItem row
            # to check (there's no catalog to be "curated in") — fall back to
            # its own ingestion-time status so an orphan/unlisted item isn't
            # silently hidden from its own publisher.
            base_qs = base_qs.filter(
                Q(curation_entries__status=CatalogCurationItem.Status.CURATED) |
                Q(catalogs__isnull=True, status=CatalogItem.Status.CURATED)
            ).distinct()

    if not user.is_authenticated:
        # Anonymous users: only items in public catalogs
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding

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

    # GroupResourceBinding on the underlying Entity (via group membership)
    group_entity_ids = GroupResourceBinding.objects.filter(
        content_type=ct_entity,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__is_public=True) |
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids) |
        Q(entity__pk__in=group_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()


def get_user_role_on_catalog_item(user, catalog_item):
    """Return the highest AccessRole the user holds over a CatalogItem.

    Resolution order (highest level wins across all sources):
      1. GroupResourceBinding on any CatalogGroup containing the item
      2. GroupResourceBinding on any parent Catalog containing the item
      3. UserResourceBinding on the underlying Entity (publisher auto-binding)
      4. GroupResourceBinding on the underlying Entity

    Returns None if the user has no access binding.
    """
    if not getattr(user, 'pk', None):
        return None
    if user.is_superuser:
        from pipes.access.models import AccessRole
        return AccessRole.objects.order_by('-level').first()

    from pipes.access.models import AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding

    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_entity = ContentType.objects.get_for_model(Entity)

    group_ids = catalog_item.catalog_groups.values_list('id', flat=True)
    catalog_ids = catalog_item.catalogs.values_list('id', flat=True)
    entity_pk = catalog_item.entity_id

    candidates = []

    # Role from CatalogGroup bindings
    for level, name, pk in GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct_group,
        group__resource_bindings__object_id__in=group_ids,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk'):
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    # Role from parent Catalog bindings
    for level, name, pk in GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct_catalog,
        group__resource_bindings__object_id__in=catalog_ids,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk'):
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    # Role from direct UserResourceBinding on the underlying entity
    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct_entity, object_id=entity_pk,
    ).select_related('role').first()
    if direct:
        candidates.append(direct.role)

    # Role from GroupResourceBinding on the underlying entity
    for level, name, pk in GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct_entity,
        group__resource_bindings__object_id=entity_pk,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk'):
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def get_visible_catalogs(user):
    """Return Catalog queryset visible to user.

    Visibility rules (OR):
      1. Catalog.is_public=True
      2. User has UserResourceBinding on the Catalog
      3. User has GroupResourceBinding via group membership on the Catalog
      4. User is superuser (sees all)
    """
    if not user.is_authenticated:
        return Catalog.objects.filter(is_public=True)

    if user.is_superuser:
        return Catalog.objects.all()

    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ct = ContentType.objects.get_for_model(Catalog)

    direct_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct,
    ).values_list('object_id', flat=True)

    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    return Catalog.objects.filter(
        Q(is_public=True) | Q(pk__in=direct_ids) | Q(pk__in=group_ids)
    ).distinct()


def user_can_curate(user, catalog):
    """True if user holds an exact Curator GroupMembership bound to this catalog.

    Unlike get_user_role_on_catalog_item (which returns the highest role across
    Catalog/CatalogGroup/Entity bindings via >=-threshold checks), this is a
    deliberate exact-match: holding Admin — even though Admin's level is
    numerically higher than Curator's — does NOT satisfy this check. Only an
    explicit Curator-role GroupMembership in a group bound to this Catalog does.
    Entity-level bindings are never consulted — curation must be explicit per
    Catalog, not inherited from owning the underlying entity/project (see
    ADR 0020).

    Superusers bypass this check, consistent with every other permission check
    in the app.
    """
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    from pipes.access.models import GroupMembership
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    return GroupMembership.objects.filter(
        user=user,
        role__name='Curator',
        group__resource_bindings__content_type=ct_catalog,
        group__resource_bindings__object_id=catalog.pk,
    ).exists()


def get_or_create_curator_group(catalog):
    """Return the catalog's dedicated curator AccessGroup, creating it (and its
    GroupResourceBinding to the catalog) on first use.

    This group exists purely to hold Curator-role GroupMemberships for this one
    catalog — it is not exposed in the general Access Groups UI as something a
    user browses or joins independently (see ADR 0020 §2).
    """
    from pipes.access.models import AccessGroup, GroupResourceBinding
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    group_name = f'Curators of {catalog.name}'
    binding = GroupResourceBinding.objects.filter(
        content_type=ct_catalog, object_id=catalog.pk, group__name=group_name,
    ).select_related('group').first()
    if binding:
        return binding.group
    group = AccessGroup.objects.create(name=group_name)
    GroupResourceBinding.objects.create(group=group, content_type=ct_catalog, object_id=catalog.pk)
    return group
