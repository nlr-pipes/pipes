from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity


def get_visible_catalog_items(user, kind, curated_only=True, catalog=None, require_approved_public=False,
                               require_binding_for_uncurated=False):
    """Return CatalogItem queryset visible to user for the given entity kind.

    Visibility rules (OR):
      1. Item belongs to a Catalog with is_public=True
      2. User has a UserResourceBinding on any Catalog containing the item
      3. User has a GroupResourceBinding (via group membership) on any Catalog containing the item
      4. User has a GroupResourceBinding (via group membership) on a CatalogGroup or
         CatalogUngroupedScope belonging to a Catalog containing the item — CatalogGroup-level
         RBAC affects editability, not visibility (ADR 0012 §6), so this grants visibility to
         every item in that Catalog, same as a direct Catalog-level binding, not just the items
         in that specific CatalogGroup
      5. User has a direct UserResourceBinding on the underlying Entity (publisher auto-binding)
      6. User has a GroupResourceBinding (via group membership) on the underlying Entity
      7. User is a superuser (sees everything)

    If curated_only=True (default), further filters to items curated via
    CatalogCurationItem — curation status is per-catalog, not a single global
    value on CatalogItem (see ADR 0020). Pass catalog=<Catalog> to require the
    item be curated specifically in that catalog; omit it for the
    catalog-agnostic OR-across-catalogs rule (curated in at least one catalog
    the item belongs to), used by pages with no single catalog in context.
    An item in no Catalog at all has no CatalogCurationItem row and is never
    considered curated, so curated_only=True excludes it entirely.
    Pass curated_only=False to include uncurated and in_curation items (admin use).

    Pass require_approved_public=True to additionally require
    CatalogItem.approved_public=True (ADR 0023) — "curated" alone only means
    internally reviewed, not cleared for public internet exposure.
    approved_public is global to the item, not per-catalog, so this check
    never needs the catalog= scoping curated_only uses. Callers reachable by
    anonymous visitors should always pass True here; a logged-in, non-admin
    internal user may still see a curated-but-not-yet-approved item.

    Pass require_binding_for_uncurated=True (only meaningful together with
    curated_only=False) to narrow visibility of UNCURATED items to an actual
    RBAC binding (Catalog/CatalogGroup/CatalogUngroupedScope/Entity), excluding
    public-catalog-membership alone from granting visibility to an uncurated
    item. Curated items are unaffected and keep the full visibility rule set
    (including public-catalog membership) — this flag only tightens the
    uncurated half of the curated_only=False union. Used by the catalog
    Inventory sections (ADR 0026), which intend "any RBAC-bound user sees
    every item regardless of curation status" — not "any authenticated user
    sees every uncurated item in a public catalog".
    """
    from pipes.catalog.models import CatalogCurationItem

    if require_binding_for_uncurated:
        if curated_only or catalog is not None:
            raise ValueError(
                'require_binding_for_uncurated is only meaningful with curated_only=False and catalog=None'
            )
        curated_qs = get_visible_catalog_items(
            user, kind, curated_only=True, require_approved_public=require_approved_public,
        )
        uncurated_qs = _get_visible_catalog_items_uncurated_binding_only(
            user, kind, require_approved_public=require_approved_public,
        )
        return (curated_qs | uncurated_qs).distinct()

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
    if require_approved_public:
        base_qs = base_qs.filter(approved_public=True)

    if not user.is_authenticated:
        # Anonymous users: only items in public catalogs
        public_catalog_ids = Catalog.objects.filter(is_public=True).values_list('id', flat=True)
        return base_qs.filter(catalogs__id__in=public_catalog_ids).distinct()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    from pipes.catalog.models import CatalogUngroupedScope

    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    ct_ungrouped = ContentType.objects.get_for_model(CatalogUngroupedScope)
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

    # Catalogs reachable via a GroupResourceBinding on one of their CatalogGroups
    # or their CatalogUngroupedScope — same parent-Catalog resolution get_visible_catalogs
    # uses, so a section-scoped grant sees every item in the catalog, not just its section.
    catgroup_ids = GroupResourceBinding.objects.filter(
        content_type=ct_group,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    catgroup_catalog_ids = CatalogGroup.objects.filter(
        pk__in=catgroup_ids,
    ).values_list('catalog_id', flat=True)

    ungrouped_scope_ids = GroupResourceBinding.objects.filter(
        content_type=ct_ungrouped,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    ungrouped_catalog_ids = CatalogUngroupedScope.objects.filter(
        pk__in=ungrouped_scope_ids,
    ).values_list('catalog_id', flat=True)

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
        Q(catalogs__id__in=catgroup_catalog_ids) |
        Q(catalogs__id__in=ungrouped_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids) |
        Q(entity__pk__in=group_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()


def _get_visible_catalog_items_uncurated_binding_only(user, kind, require_approved_public=False):
    """Internal helper for get_visible_catalog_items(require_binding_for_uncurated=True).

    Returns UNCURATED (not curated-in-any-catalog) items of `kind` visible to
    `user` via an actual RBAC binding — Catalog/CatalogGroup/CatalogUngroupedScope/
    Entity — deliberately excluding the public-catalog-membership rule that
    get_visible_catalog_items otherwise applies uniformly. Anonymous users have
    no bindings, so this always returns an empty queryset for them.
    """
    from pipes.catalog.models import CatalogCurationItem

    base_qs = CatalogItem.objects.filter(entity__kind=kind).exclude(
        curation_entries__status=CatalogCurationItem.Status.CURATED
    ).distinct()
    if require_approved_public:
        base_qs = base_qs.filter(approved_public=True)

    if not user.is_authenticated:
        return base_qs.none()

    if user.is_superuser:
        return base_qs

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    from pipes.catalog.models import CatalogUngroupedScope

    ct_catalog = ContentType.objects.get_for_model(Catalog)
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    ct_ungrouped = ContentType.objects.get_for_model(CatalogUngroupedScope)
    ct_entity = ContentType.objects.get_for_model(Entity)

    direct_catalog_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_catalog,
    ).values_list('object_id', flat=True)

    group_catalog_ids = GroupResourceBinding.objects.filter(
        content_type=ct_catalog,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    catgroup_ids = GroupResourceBinding.objects.filter(
        content_type=ct_group,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    catgroup_catalog_ids = CatalogGroup.objects.filter(
        pk__in=catgroup_ids,
    ).values_list('catalog_id', flat=True)

    ungrouped_scope_ids = GroupResourceBinding.objects.filter(
        content_type=ct_ungrouped,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    ungrouped_catalog_ids = CatalogUngroupedScope.objects.filter(
        pk__in=ungrouped_scope_ids,
    ).values_list('catalog_id', flat=True)

    direct_entity_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct_entity,
    ).values_list('object_id', flat=True)

    group_entity_ids = GroupResourceBinding.objects.filter(
        content_type=ct_entity,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    visible_q = (
        Q(catalogs__id__in=direct_catalog_ids) |
        Q(catalogs__id__in=group_catalog_ids) |
        Q(catalogs__id__in=catgroup_catalog_ids) |
        Q(catalogs__id__in=ungrouped_catalog_ids) |
        Q(entity__pk__in=direct_entity_ids) |
        Q(entity__pk__in=group_entity_ids)
    )
    return base_qs.filter(visible_q).distinct()


def get_curation_chips(catalog_item, user, visible_catalog_ids=None):
    """Return one dict per catalog this item belongs to, with that catalog's
    curation status, ordered by catalog name — restricted to catalogs `user`
    can actually see (via get_visible_catalogs), so a private catalog's name
    and curation status never leak to an anonymous visitor or an unbound
    logged-in user (Finding #1, final review).

    Pass `visible_catalog_ids` (an iterable/queryset of Catalog pks) to reuse
    a single get_visible_catalogs(user) computation across many items in a
    loop, instead of recomputing it per call.
    """
    from pipes.catalog.models import CatalogCurationItem
    if visible_catalog_ids is None:
        visible_catalog_ids = get_visible_catalogs(user).values_list('pk', flat=True)
    entries = (
        CatalogCurationItem.objects
        .filter(item=catalog_item, catalog_id__in=visible_catalog_ids)
        .select_related('catalog')
        .order_by('catalog__name')
    )
    return [
        {
            'catalog_id': e.catalog_id,
            'catalog_name': e.catalog.name,
            'status': e.status,
            'status_label': CatalogCurationItem.Status(e.status).label,
        }
        for e in entries
    ]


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
      4. User has GroupResourceBinding via group membership on a CatalogGroup
         or CatalogUngroupedScope belonging to the Catalog — a section-scoped
         grant (e.g. Curator on one CatalogGroup) is otherwise unreachable from
         anywhere but a direct /catalogs/<pk>/ Manage page URL, since
         user_can_curate_any_scope already treats these as valid grants on
         the parent catalog.
      5. User is superuser (sees all)
    """
    if not user.is_authenticated:
        return Catalog.objects.filter(is_public=True)

    if user.is_superuser:
        return Catalog.objects.all()

    return Catalog.objects.filter(
        Q(is_public=True) | Q(pk__in=_bound_catalog_pk_subqueries(user))
    ).distinct()


def _bound_catalog_pk_subqueries(user):
    """Return a queryset of Catalog pks the user is RBAC-bound to (no public term).

    A binding (UserResourceBinding, or GroupResourceBinding via membership) on the
    Catalog itself, any of its CatalogGroups, or its CatalogUngroupedScope all
    resolve back to the parent catalog. Shared by get_visible_catalogs and
    pipes.catalog.helpers.visibility.bound_catalog_ids.
    """
    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    from pipes.catalog.models import CatalogUngroupedScope

    ct = ContentType.objects.get_for_model(Catalog)
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    ct_ungrouped = ContentType.objects.get_for_model(CatalogUngroupedScope)

    def _bound(content_type):
        direct = UserResourceBinding.objects.filter(
            user=user, content_type=content_type).values_list('object_id', flat=True)
        via_group = GroupResourceBinding.objects.filter(
            content_type=content_type, group__memberships__user=user,
        ).values_list('object_id', flat=True)
        return Q(pk__in=direct) | Q(pk__in=via_group)

    catalog_ids = Catalog.objects.filter(_bound(ct)).values_list('pk', flat=True)
    group_catalog_ids = CatalogGroup.objects.filter(_bound(ct_group)).values_list(
        'catalog_id', flat=True)
    ungrouped_catalog_ids = CatalogUngroupedScope.objects.filter(
        _bound(ct_ungrouped)).values_list('catalog_id', flat=True)
    return Catalog.objects.filter(
        Q(pk__in=catalog_ids) | Q(pk__in=group_catalog_ids) | Q(pk__in=ungrouped_catalog_ids)
    ).values_list('pk', flat=True)


def user_can_curate(user, catalog):
    """True if user holds a Curator GroupMembership in ANY AccessGroup bound to
    this catalog via GroupResourceBinding — a plain role+binding query, the
    same structural pattern as get_user_role_on_object, with no dedicated or
    auto-provisioned curator group and no group-name matching (ADR 0021).

    Unlike get_user_role_on_catalog_item (which returns the highest role across
    Catalog/CatalogGroup/Entity bindings via >=-threshold checks), this is a
    deliberate exact-match on role name: holding Admin — even though Admin's
    level is numerically higher than Curator's — does NOT satisfy this check.
    Entity-level bindings are never consulted — curation must be explicit per
    Catalog, not inherited from owning the underlying entity/project.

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


def user_can_curate_group(user, catalog_group):
    """Same shape as user_can_curate, scoped to a Curator GroupMembership in
    any AccessGroup bound to this specific CatalogGroup. Does NOT fall back to
    catalog-wide curator status — callers that want "catalog-wide OR this
    group" should check user_can_curate(user, catalog_group.catalog)
    separately, or call user_can_curate_any_scope (ADR 0021)."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    from pipes.access.models import GroupMembership
    ct_group = ContentType.objects.get_for_model(CatalogGroup)
    return GroupMembership.objects.filter(
        user=user,
        role__name='Curator',
        group__resource_bindings__content_type=ct_group,
        group__resource_bindings__object_id=catalog_group.pk,
    ).exists()


def user_can_curate_ungrouped(user, catalog):
    """Same shape as user_can_curate_group, scoped to this catalog's
    CatalogUngroupedScope row (if one exists — a catalog with no scope row
    has nothing bound, so nobody is ungrouped-scope curator yet). Does NOT
    fall back to catalog-wide curator status."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    from pipes.access.models import GroupMembership
    from pipes.catalog.models import CatalogUngroupedScope
    scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
    if scope is None:
        return False
    ct_scope = ContentType.objects.get_for_model(CatalogUngroupedScope)
    return GroupMembership.objects.filter(
        user=user,
        role__name='Curator',
        group__resource_bindings__content_type=ct_scope,
        group__resource_bindings__object_id=scope.pk,
    ).exists()


def user_can_curate_any_scope(user, catalog):
    """True if user can curate this catalog — catalog-wide, via this catalog's
    CatalogUngroupedScope row, or via any CatalogGroup within it. Used to gate
    whether the catalog Manage page's curation controls are reachable at
    all; actual per-item edit permission still resolves each scope individually (see
    CatalogItemCurateView)."""
    if user_can_curate(user, catalog):
        return True
    if user_can_curate_ungrouped(user, catalog):
        return True
    return any(
        user_can_curate_group(user, cg) for cg in CatalogGroup.objects.filter(catalog=catalog)
    )


def render_catalog_collaborators(request, catalog, error=None, template_name=None):
    """Re-render a Catalog's Collaborators panel with the same controls CatalogDetailView renders.

    `template_name`, when given, is forwarded to `render_collaborators_partial` —
    pass `'partials/curation-section-access.html'` for the catalog Manage page's
    inline (no-modal) catalog-wide panel; this is `catalog-detail.html`'s only
    caller.
    """
    from pipes.access.utils import render_collaborators_partial

    kwargs = {
        'error': error,
        'create_url_name': 'catalog_access_group_create',
        'member_add_url_name': 'catalog_access_group_member_add',
        'member_remove_url_name': 'catalog_access_group_member_remove',
        'member_role_update_url_name': 'catalog_access_group_member_role_update',
        'invite_create_url_name': 'catalog_access_group_invite_create',
        'invite_send_url_name': 'catalog_access_group_invite_send',
        'invite_revoke_url_name': 'catalog_access_group_invite_revoke',
        'invite_update_url_name': 'catalog_access_group_invite_update',
    }
    if template_name:
        kwargs['template_name'] = template_name
    return render_collaborators_partial(
        request, catalog, 'catalog_access_group_add', 'catalog_access_group_revoke', **kwargs,
    )


def render_catalog_ungrouped_collaborators(request, catalog, error=None):
    """Re-render a Catalog's Ungrouped-scope Collaborators panel. Lazily
    get-or-creates the CatalogUngroupedScope row — called only from mutating
    (POST) paths, never from the GET-rendered catalog Manage page.

    This scope has no legacy (modal) caller at all — it always renders the
    Manage page's inline access-area shape.
    """
    from pipes.access.utils import render_collaborators_partial, user_has_role_on_object
    from pipes.catalog.models import CatalogUngroupedScope

    scope, _ = CatalogUngroupedScope.objects.get_or_create(catalog=catalog)
    is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
    # The ungrouped-scope URL scheme is keyed only on the parent Catalog's pk (one scope
    # row per catalog, no separate id segment) — url_pk_override swaps `scope.pk` for
    # `catalog.pk` as the final path segment while bindings are still queried against
    # `scope` itself.
    return render_collaborators_partial(
        request, scope, 'catalog_ungrouped_access_group_add', 'catalog_ungrouped_access_group_revoke',
        error=error,
        create_url_name='catalog_ungrouped_access_group_create',
        member_add_url_name='catalog_ungrouped_access_group_member_add',
        member_remove_url_name='catalog_ungrouped_access_group_member_remove',
        member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
        invite_create_url_name='catalog_ungrouped_access_group_invite_create',
        invite_send_url_name='catalog_ungrouped_access_group_invite_send',
        invite_revoke_url_name='catalog_ungrouped_access_group_invite_revoke',
        invite_update_url_name='catalog_ungrouped_access_group_invite_update',
        is_admin_override=is_admin,
        url_pk_override=catalog.pk,
        template_name='partials/curation-section-access.html',
    )


def render_catalog_group_collaborators(request, catalog_group, error=None, template_name=None):
    """Re-render a CatalogGroup's Collaborators panel with the same controls CatalogDetailView renders.

    `is_admin` is inherited from the parent Catalog — a CatalogGroup has no own-admin concept.

    `template_name`, when given, is forwarded to `render_collaborators_partial` —
    pass `'partials/curation-section-access.html'` for the catalog Manage page's
    inline (no-modal) per-group shape; this is `catalog-detail.html`'s only caller.
    """
    from pipes.access.utils import render_collaborators_partial, user_has_role_on_object

    catalog = catalog_group.catalog
    is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
    kwargs = {
        'error': error,
        'add_url_prefix_args': [catalog.pk],
        'revoke_url_prefix_args': [catalog.pk],
        'create_url_name': 'catalog_group_access_group_create',
        'member_add_url_name': 'catalog_group_access_group_member_add',
        'member_remove_url_name': 'catalog_group_access_group_member_remove',
        'member_role_update_url_name': 'catalog_group_access_group_member_role_update',
        'invite_create_url_name': 'catalog_group_access_group_invite_create',
        'invite_send_url_name': 'catalog_group_access_group_invite_send',
        'invite_revoke_url_name': 'catalog_group_access_group_invite_revoke',
        'invite_update_url_name': 'catalog_group_access_group_invite_update',
        'is_admin_override': is_admin,
    }
    if template_name:
        kwargs['template_name'] = template_name
    return render_collaborators_partial(
        request, catalog_group, 'catalog_group_access_group_add', 'catalog_group_access_group_revoke',
        **kwargs,
    )


def build_catalog_item_record_info(item, source_configs, config_url_name=None, user=None):
    """Build the shared "Record Logs" card data for a CatalogItem, used
    identically by CatalogModelDetailView, CatalogDatasetDetailView, and
    CatalogItemCurateView (via partials/record-logs.html) — one method and
    one rendering so all three pages show the same record history for an
    item, in plain label/value form rather than a log line.

    Returns a dict with up to four keys, each present only when that event
    actually happened on this item ("log records if have"):
      - 'ingested': a list of {name, name_url, format, actor, timestamp},
        one per source ConfigRecord that ingested this entity.
      - 'created': {actor, timestamp} — always present (CatalogItem.created_at
        is auto_now_add).
      - 'updated': {actor, timestamp} — from the entity version's latest save.
      - 'published': {actor, timestamp} — from CatalogItem.approved_public's
        most recent approval (global to the item, not per-catalog, ADR 0023).

    A source's `name_url` is only set when `user` actually holds a role (any
    level, i.e. at least Viewer) on that ConfigRecord — the same minimum
    `ConfigRecordUpdateView.get` itself requires to view the record's raw
    content — so a user without access to that config's TOML/JSON/YAML sees
    the name as plain text instead of a dead or forbidden link.
    """
    from django.urls import reverse

    from pipes.access.utils import user_has_role_on_object

    def _actor(actor_user):
        if actor_user is None:
            return None
        return actor_user.get_full_name() or actor_user.email

    info = {}

    sources = []
    for cfg in source_configs:
        name_url = None
        if config_url_name and user is not None and (
            getattr(user, 'is_superuser', False) or user_has_role_on_object(user, cfg, min_level=1)
        ):
            name_url = reverse(config_url_name, kwargs={'pk': cfg.pk}) + f'?kind={cfg.context_kind}'
        sources.append({
            'name': cfg.name,
            'name_url': name_url,
            'format': cfg.format,
            'actor': _actor(cfg.created_by),
            'timestamp': cfg.created_at,
        })
    if sources:
        info['ingested'] = sources

    if item.created_at:
        info['created'] = {'actor': _actor(item.created_by), 'timestamp': item.created_at}

    ev = item.entity_version
    if ev.updated_at:
        info['updated'] = {'actor': _actor(ev.updated_by), 'timestamp': ev.updated_at}

    if item.published_at:
        info['published'] = {'actor': _actor(item.published_by), 'timestamp': item.published_at}

    return info


def build_catalog_record_info(catalog):
    """Build the catalog Manage page's "Record Logs" card data (for the
    Catalog object itself, not a CatalogItem), in the same {created, updated,
    ...} shape as build_catalog_item_record_info so both pages can render
    with the same partials/record-logs.html. A Catalog has no source
    ConfigRecords or publication state of its own, just creation and the
    latest update."""
    def _actor(user):
        if user is None:
            return None
        return user.get_full_name() or user.email

    info = {}

    if catalog.created_at:
        info['created'] = {'actor': _actor(catalog.created_by), 'timestamp': catalog.created_at}

    if catalog.updated_at:
        info['updated'] = {'actor': _actor(catalog.updated_by), 'timestamp': catalog.updated_at}

    return info
