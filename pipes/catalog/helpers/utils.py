from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.urls import reverse

from pipes.catalog.models import Catalog, CatalogGroup


def get_visible_catalogs(user):
    """Return Catalog queryset visible to user.

    Visibility rules (OR):
      1. Catalog.is_public=True
      2. User has UserResourceBinding on the Catalog
      3. User has GroupResourceBinding via group membership on the Catalog
      4. User has a UserResourceBinding, or a GroupResourceBinding via group
         membership, on a CatalogGroup or CatalogUngroupedScope belonging to
         the Catalog — a section-scoped grant (e.g. Curator on one
         CatalogGroup) is otherwise unreachable from anywhere but a direct
         /catalogs/<pk>/ Manage page URL, since user_can_curate_any_scope
         already treats these as valid grants on the parent catalog.
      5. User is superuser (sees all)
    """
    if not user.is_authenticated:
        return Catalog.objects.filter(is_public=True)

    if user.is_superuser:
        return Catalog.objects.all()

    return Catalog.objects.filter(
        Q(is_public=True) | Q(pk__in=_bound_catalog_pk_subqueries(user))
    ).distinct()


def get_submittable_catalogs(user):
    """Catalogs a user may publish a master into: those they hold a role on
    (the Catalog itself, one of its groups or its ungrouped scope), and every
    catalog for a superuser. A catalog that is merely public does not qualify."""
    if not user.is_authenticated:
        return Catalog.objects.none()
    if user.is_superuser:
        return Catalog.objects.all()
    return Catalog.objects.filter(pk__in=_bound_catalog_pk_subqueries(user)).distinct()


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


# Roles that may curate at the scope they are bound to (ADR 0029 §7): a Curator, or an
# Admin of that same scope. Matched by role name, never by a level threshold.
CURATION_ROLE_NAMES = ('Curator', 'Admin')


def _holds_curation_role(user, resource):
    """True if `user` holds Curator or Admin on `resource` itself, through an access
    group bound to it (GroupResourceBinding + GroupMembership) or a direct
    UserResourceBinding (e.g. the catalog creator's Admin). Superusers always pass.
    Entity-level bindings are never consulted: owning the master doesn't let you
    curate a catalog's copy."""
    if getattr(user, 'is_superuser', False):
        return True
    if not getattr(user, 'pk', None):
        return False
    from pipes.access.models import GroupMembership, UserResourceBinding
    ct = ContentType.objects.get_for_model(type(resource))
    if GroupMembership.objects.filter(
        user=user,
        role__name__in=CURATION_ROLE_NAMES,
        group__resource_bindings__content_type=ct,
        group__resource_bindings__object_id=resource.pk,
    ).exists():
        return True
    return UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=resource.pk, role__name__in=CURATION_ROLE_NAMES,
    ).exists()


def user_can_curate(user, catalog):
    """True if user can curate every item in this catalog: Curator or Admin on the
    Catalog itself (ADR 0029 §7)."""
    return _holds_curation_role(user, catalog)


def user_can_curate_group(user, catalog_group):
    """True if user is Curator or Admin on this specific CatalogGroup. Does NOT fall
    back to catalog-wide status: callers that want "catalog-wide OR this group"
    check user_can_curate(user, catalog_group.catalog) too, or call
    user_can_curate_any_scope."""
    return _holds_curation_role(user, catalog_group)


def user_can_curate_ungrouped(user, catalog):
    """True if user is Curator or Admin on this catalog's CatalogUngroupedScope row
    (a catalog with no scope row has nothing bound there yet). Does NOT fall back
    to catalog-wide status."""
    if getattr(user, 'is_superuser', False):
        return True
    from pipes.catalog.models import CatalogUngroupedScope
    scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
    if scope is None:
        return False
    return _holds_curation_role(user, scope)


def user_can_curate_any_scope(user, catalog):
    """True if user can curate this catalog — catalog-wide, via this catalog's
    CatalogUngroupedScope row, or via any CatalogGroup within it. Used to gate
    whether the catalog Manage page's curation controls are reachable at
    all; actual per-item permission still resolves each item's own scope (see
    pipes.catalog.helpers.visibility.user_can_curate_item, used by
    CatalogItemActionView)."""
    if user_can_curate(user, catalog):
        return True
    if user_can_curate_ungrouped(user, catalog):
        return True
    return any(
        user_can_curate_group(user, cg) for cg in CatalogGroup.objects.filter(catalog=catalog)
    )


def render_catalog_collaborators(request, catalog, error=None, template_name=None, notice=None):
    """Re-render a Catalog's Collaborators panel with the same controls CatalogDetailView renders.

    `template_name`, when given, is forwarded to `render_collaborators_partial` —
    pass `'partials/curation-section-access.html'` for the catalog Manage page's
    inline (no-modal) catalog-wide panel; this is `catalog-detail.html`'s only
    caller.
    """
    from pipes.access.utils import render_collaborators_partial

    kwargs = {
        'error': error,
        'notice': notice,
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


INLINE_ACCESS_TEMPLATE = 'partials/curation-section-access.html'


def section_notify_context(catalog, catalog_group=None):
    """The per-section "Send curation reminder email" button's context (ADR 0024):
    preview/send URLs and the section name, for one CatalogGroup or, with
    `catalog_group=None`, the Ungrouped Items section. CatalogDetailView and the
    HTMX re-renders of a section's access panel both use it, so the button stays
    after every change to the panel."""
    if catalog_group is None:
        return {
            'notify_preview_url': reverse('catalog_ungrouped_notify_curators_preview', args=[catalog.pk]),
            'notify_send_url': reverse('catalog_ungrouped_notify_curators_send', args=[catalog.pk]),
            'notify_group_name': 'Ungrouped Items',
        }
    args = [catalog.pk, catalog_group.pk]
    return {
        'notify_preview_url': reverse('catalog_group_notify_curators_preview', args=args),
        'notify_send_url': reverse('catalog_group_notify_curators_send', args=args),
        'notify_group_name': catalog_group.name,
    }


def render_catalog_ungrouped_collaborators(request, catalog, error=None, notice=None):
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
        error=error, notice=notice,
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
        template_name=INLINE_ACCESS_TEMPLATE,
        extra_context=section_notify_context(catalog),
    )


def render_catalog_group_collaborators(request, catalog_group, error=None, template_name=None, notice=None):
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
        'notice': notice,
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
    if template_name == INLINE_ACCESS_TEMPLATE:
        kwargs['extra_context'] = section_notify_context(catalog, catalog_group)
    return render_collaborators_partial(
        request, catalog_group, 'catalog_group_access_group_add', 'catalog_group_access_group_revoke',
        **kwargs,
    )


def build_catalog_item_record_info(entity, source_configs, config_url_name=None, user=None):
    """Build the "Record Logs" card data for a master Entity (rendered by
    partials/record-logs.html), in plain label/value form rather than a log line.

    Returns a dict with up to three keys, each present only when that event
    actually happened on this item ("log records if have"):
      - 'ingested': a list of {name, name_url, format, actor, timestamp},
        one per source ConfigRecord that ingested this entity.
      - 'created': {actor, timestamp} — from the entity's creation.
      - 'updated': {actor, timestamp} — from the current version's latest save.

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

    if entity.created_at:
        info['created'] = {'actor': _actor(entity.created_by), 'timestamp': entity.created_at}

    ev = entity.current_version
    if ev is not None and ev.updated_at:
        info['updated'] = {'actor': _actor(ev.updated_by), 'timestamp': ev.updated_at}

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


def item_sort_key(item):
    """Order of a catalog's items on Browse and Manage alike: by the name the
    live copy shows (the entity name when there is none), then pk."""
    meta = item.live_metadata or {}
    name = meta.get('display_name') or meta.get('name') or item.entity.name or ''
    return (name.lower(), item.pk)
