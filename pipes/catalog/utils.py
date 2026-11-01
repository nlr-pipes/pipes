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
    An item in no Catalog at all has no CatalogCurationItem row and is never
    considered curated, so curated_only=True excludes it entirely.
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
            base_qs = base_qs.filter(
                curation_entries__status=CatalogCurationItem.Status.CURATED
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


def _find_curator_group(content_type, object_id, name):
    """Return the one AccessGroup named `name` bound to (content_type, object_id),
    or None. Matching on content-type+object-id ALONE is not safe once more than
    one dedicated curator group can be bound to the same (content_type, object_id)
    pair (e.g. catalog-wide and ungrouped are both bound to (Catalog, catalog.pk)),
    so every curator-scope lookup pins down the exact group by name too."""
    from pipes.access.models import GroupResourceBinding
    binding = GroupResourceBinding.objects.filter(
        content_type=content_type, object_id=object_id, group__name=name,
    ).select_related('group').first()
    return binding.group if binding else None


def _get_or_create_curator_group(content_type, object_id, name):
    """Return the dedicated curator AccessGroup named `name` bound to
    (content_type, object_id), creating it (and its GroupResourceBinding) on
    first use. This group exists purely to hold Curator-role GroupMemberships
    for one curation scope — it is not exposed in the general Access Groups UI
    as something a user browses or joins independently (see ADR 0020 §2)."""
    from pipes.access.models import AccessGroup, GroupResourceBinding
    group = _find_curator_group(content_type, object_id, name)
    if group:
        return group
    group = AccessGroup.objects.create(name=name)
    GroupResourceBinding.objects.create(group=group, content_type=content_type, object_id=object_id)
    return group


def _user_has_curator_membership(user, group):
    if group is None:
        return False
    from pipes.access.models import GroupMembership
    return GroupMembership.objects.filter(user=user, group=group, role__name='Curator').exists()


def _catalog_wide_curator_group_name(catalog):
    return f'Curators of {catalog.name}'


def _catalog_group_curator_group_name(catalog_group):
    return f'Curators of {catalog_group.catalog.name} / {catalog_group.name}'


def _ungrouped_curator_group_name(catalog):
    return f'Curators of {catalog.name} (Ungrouped)'


def get_or_create_curator_group(catalog):
    """Return the catalog's dedicated catalog-wide curator AccessGroup, creating
    it (and its GroupResourceBinding to the catalog) on first use. A member here
    can curate every section of the catalog (see ADR 0020 §2)."""
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    return _get_or_create_curator_group(ct_catalog, catalog.pk, _catalog_wide_curator_group_name(catalog))


def get_or_create_group_curator_group(catalog_group):
    """Return the dedicated curator AccessGroup scoped to just this CatalogGroup
    ("section"), creating it on first use."""
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    return _get_or_create_curator_group(
        ct_group, catalog_group.pk, _catalog_group_curator_group_name(catalog_group),
    )


def get_or_create_ungrouped_curator_group(catalog):
    """Return the dedicated curator AccessGroup scoped to this catalog's
    ungrouped items (items in no CatalogGroup), creating it on first use. Bound
    to the same (Catalog, catalog.pk) target as the catalog-wide group — the two
    are disambiguated purely by group name."""
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    return _get_or_create_curator_group(ct_catalog, catalog.pk, _ungrouped_curator_group_name(catalog))


def find_curator_group(catalog):
    """Return the catalog's dedicated catalog-wide curator AccessGroup if it
    already exists, else None — never creates it. Use this for read-only
    contexts (e.g. rendering the Curation page) so merely *viewing* a section
    doesn't silently provision an empty, unused curator group and its
    GroupResourceBinding; use get_or_create_curator_group only when actually
    granting a curator."""
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    return _find_curator_group(ct_catalog, catalog.pk, _catalog_wide_curator_group_name(catalog))


def find_group_curator_group(catalog_group):
    """Read-only counterpart to get_or_create_group_curator_group — returns
    None if no curator has ever been assigned to this CatalogGroup yet."""
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    return _find_curator_group(ct_group, catalog_group.pk, _catalog_group_curator_group_name(catalog_group))


def find_ungrouped_curator_group(catalog):
    """Read-only counterpart to get_or_create_ungrouped_curator_group — returns
    None if no curator has ever been assigned to this catalog's ungrouped
    scope yet."""
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    return _find_curator_group(ct_catalog, catalog.pk, _ungrouped_curator_group_name(catalog))


def user_can_curate(user, catalog):
    """True if user holds an exact Curator GroupMembership in this catalog's
    dedicated catalog-wide curator group. A catalog-wide Curator can curate
    every section of the catalog (see ADR 0020 §1-2; group/ungrouped scoping
    added on top of it).

    Unlike get_user_role_on_catalog_item (which returns the highest role across
    Catalog/CatalogGroup/Entity bindings via >=-threshold checks), this is a
    deliberate exact-match: holding Admin — even though Admin's level is
    numerically higher than Curator's — does NOT satisfy this check. Entity-level
    bindings are never consulted — curation must be explicit per Catalog, not
    inherited from owning the underlying entity/project.

    Superusers bypass this check, consistent with every other permission check
    in the app.
    """
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    group = _find_curator_group(ct_catalog, catalog.pk, _catalog_wide_curator_group_name(catalog))
    return _user_has_curator_membership(user, group)


def user_can_curate_group(user, catalog_group):
    """True if user holds an exact Curator GroupMembership in this specific
    CatalogGroup's dedicated curator group. Does NOT fall back to catalog-wide
    curator status — callers that want "catalog-wide OR this group" should check
    user_can_curate(user, catalog_group.catalog) separately (see ADR 0020 §1 for
    why this stays exact-match)."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    group = _find_curator_group(ct_group, catalog_group.pk, _catalog_group_curator_group_name(catalog_group))
    return _user_has_curator_membership(user, group)


def user_can_curate_ungrouped(user, catalog):
    """True if user holds an exact Curator GroupMembership in this catalog's
    dedicated ungrouped-items curator group. Does NOT fall back to catalog-wide
    curator status — see user_can_curate_group."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    ct_catalog = ContentType.objects.get_for_model(Catalog)
    group = _find_curator_group(ct_catalog, catalog.pk, _ungrouped_curator_group_name(catalog))
    return _user_has_curator_membership(user, group)


def curator_scope_context(group, add_url_name, remove_url_name, url_args_prefix, extra_members=None, error=None):
    """Build the template context for one curator-assignment scope's management
    panel (`partials/curator-scope.html`) — shared by the catalog-wide,
    per-CatalogGroup, and ungrouped curator Add/Remove views.

    `group` is the scope's own dedicated curator AccessGroup (editable here —
    each member gets a precomputed `.remove_url`). `extra_members` is an
    optional read-only list of GroupMembership rows from a *different* scope
    (e.g. the catalog-wide group, shown inside a group-scoped panel so Admins
    can see who already has rights there without managing them from this
    panel) — each is tagged `.is_catalog_wide = True` for display.
    """
    from django.urls import reverse
    members = list(group.memberships.select_related('user').order_by('user__email')) if group else []
    for m in members:
        m.remove_url = reverse(remove_url_name, args=url_args_prefix + [m.user.pk])
    for m in (extra_members or []):
        m.is_catalog_wide = True
    return {
        'curator_members': members,
        'extra_curators': extra_members or [],
        'add_url': reverse(add_url_name, args=url_args_prefix),
        'error': error,
    }


def user_can_curate_any_scope(user, catalog):
    """True if user can curate ANY section of this catalog — catalog-wide, any
    CatalogGroup, or ungrouped. Used to gate whether the Curation page/entry
    point is reachable at all; actual per-item edit permission still resolves
    each scope individually (see CatalogItemCurateView)."""
    if user_can_curate(user, catalog):
        return True
    if user_can_curate_ungrouped(user, catalog):
        return True
    return any(
        user_can_curate_group(user, cg) for cg in CatalogGroup.objects.filter(catalog=catalog)
    )
