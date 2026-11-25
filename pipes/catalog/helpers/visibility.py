"""Visibility and permission helpers for per-catalog CatalogItem rows and masters (ADR 0029 §7-§8).

Single source of who-can-see/do-what. Pending content is never exposed to a viewer
who fails `can_see_pending`; every list helper here returns rows only, and callers
read `live_metadata` unless `can_see_pending` is true for that row.
"""
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.helpers.utils import (
    _bound_catalog_pk_subqueries,
    get_visible_catalogs,
    user_can_curate,
    user_can_curate_any_scope,
    user_can_curate_group,
    user_can_curate_ungrouped,
)
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.domain.models import Entity


def _is_superuser(user):
    return bool(getattr(user, 'is_superuser', False))


def _is_authenticated(user):
    return bool(getattr(user, 'is_authenticated', False))


def bound_catalog_ids(user):
    """Catalog pks reached via a binding on the Catalog, a CatalogGroup or the
    ungrouped scope. Public-catalog access alone is never included."""
    if not _is_authenticated(user):
        return set()
    return set(_bound_catalog_pk_subqueries(user))


def is_catalog_admin(user, catalog):
    if _is_superuser(user):
        return True
    return user_has_role_on_object(user, catalog, min_level=5)


def user_can_curate_item(user, item):
    """Curator or Admin at the item's scope (ADR 0029 §7): on the catalog (every item),
    or on the item's group, or on the ungrouped section when it has no group."""
    if user_can_curate(user, item.catalog):
        return True
    if item.group_id is not None:
        return user_can_curate_group(user, item.group)
    return user_can_curate_ungrouped(user, item.catalog)


def can_see_pending(user, item):
    if _is_superuser(user):
        return True
    return user_can_curate_item(user, item) or is_catalog_admin(user, item.catalog)


def pending_visibility(user, catalog, groups):
    """`can_see_pending` for every item of one catalog, with a fixed number of
    queries: returns a function of an item. `groups` are the catalog's CatalogGroups."""
    if not _is_authenticated(user):
        return lambda item: False
    if is_catalog_admin(user, catalog) or user_can_curate(user, catalog):
        return lambda item: True
    curated_groups = {g.pk for g in groups if user_can_curate_group(user, g)}
    curates_ungrouped = user_can_curate_ungrouped(user, catalog)
    return lambda item: (
        item.group_id in curated_groups if item.group_id is not None else curates_ungrouped
    )


def _scope(qs, kind, catalog):
    if kind is not None:
        qs = qs.filter(entity__kind=kind)
    if catalog is not None:
        qs = qs.filter(catalog=catalog)
    return qs


def live_items(user, kind=None, catalog=None):
    """Items with a live copy, not archived, in a catalog the viewer can see."""
    qs = CatalogItem.objects.filter(archived=False, live_metadata__isnull=False)
    if not _is_authenticated(user):
        qs = qs.filter(catalog__is_public=True, approved_public=True)
    elif not _is_superuser(user):
        qs = qs.filter(catalog__in=get_visible_catalogs(user))
    return _scope(qs, kind, catalog).distinct()


def status_visible_items(user, kind=None, catalog=None):
    """live_items plus, for RBAC-bound viewers, in-progress rows (no live copy)
    as status-only. Public-catalog membership alone never reveals those rows."""
    if _is_superuser(user):
        qs = CatalogItem.objects.filter(archived=False)
        return _scope(qs, kind, catalog).distinct()
    live = live_items(user, kind, catalog)
    if not _is_authenticated(user):
        return live
    status_only = CatalogItem.objects.filter(
        archived=False, live_metadata__isnull=True,
        catalog_id__in=bound_catalog_ids(user),
    )
    status_only = _scope(status_only, kind, catalog)
    return CatalogItem.objects.filter(
        Q(pk__in=live.values('pk')) | Q(pk__in=status_only.values('pk'))
    ).distinct()


def archived_items(user, catalog):
    if not _is_authenticated(user):
        return CatalogItem.objects.none()
    if is_catalog_admin(user, catalog) or user_can_curate_any_scope(user, catalog):
        return CatalogItem.objects.filter(catalog=catalog, archived=True)
    return CatalogItem.objects.none()


def _entity_binding_exists(user, entity):
    if not getattr(user, 'pk', None):
        return False
    ct = ContentType.objects.get_for_model(Entity)
    return (
        UserResourceBinding.objects.filter(
            user=user, content_type=ct, object_id=entity.pk).exists()
        or GroupResourceBinding.objects.filter(
            content_type=ct, object_id=entity.pk, group__memberships__user=user).exists()
    )


def bound_entity_ids(user, entity_ids):
    """Entity pks (of `entity_ids`) the user holds an Entity binding on, via a
    UserResourceBinding or a GroupResourceBinding through membership. Two
    queries regardless of how many ids; set-based twin of user_can_see_master
    (superusers are not special-cased here, callers handle them)."""
    if not getattr(user, 'pk', None):
        return set()
    ct = ContentType.objects.get_for_model(Entity)
    urb = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id__in=entity_ids).values_list('object_id', flat=True)
    grb = GroupResourceBinding.objects.filter(
        content_type=ct, object_id__in=entity_ids, group__memberships__user=user,
    ).values_list('object_id', flat=True)
    return set(urb) | set(grb)


def user_can_see_master(user, entity):
    if _is_superuser(user):
        return True
    return _entity_binding_exists(user, entity)


def user_can_edit_master(user, entity):
    if not entity.is_active:
        return False
    if _is_superuser(user):
        return True
    return user_has_role_on_object(user, entity, min_level=3)


def visible_masters(user, kind):
    qs = Entity.objects.filter(kind=kind)
    if _is_superuser(user):
        return qs
    via_copy = status_visible_items(user, kind).values('entity_id')
    cond = Q(pk__in=via_copy)
    if getattr(user, 'pk', None):
        ct = ContentType.objects.get_for_model(Entity)
        urb = UserResourceBinding.objects.filter(
            user=user, content_type=ct).values('object_id')
        grb = GroupResourceBinding.objects.filter(
            content_type=ct, group__memberships__user=user).values('object_id')
        cond |= Q(is_active=True) & (Q(pk__in=urb) | Q(pk__in=grb))
    return qs.filter(cond).distinct()


def catalog_chips(entity, user):
    rows = (
        status_visible_items(user).filter(entity=entity)
        .select_related('catalog').order_by('catalog__name', 'pk')
    )
    return [_chip(it) for it in rows]


def _chip(it):
    return {
        'item_id': it.pk,
        'catalog_id': it.catalog_id,
        'catalog_name': it.catalog.name,
        # The status of the version viewers see (ADR 0029 §2).
        'status': it.display_status,
        'status_label': CatalogItemStatus(it.display_status).label,
        'approved_public': it.approved_public,
        'archived': it.archived,
        'has_pending_update': it.has_pending and it.has_live,
        'version_name': it.version_name,
        'updated_at': it.updated_at,
    }


def catalog_chips_by_entity(entities, user):
    """Batched `catalog_chips`: one status_visible_items query for all `entities`,
    grouped by entity pk. Same dict shape and ordering as `catalog_chips`; entities
    with no visible copy are absent from the result."""
    entity_ids = [e.pk for e in entities]
    if not entity_ids:
        return {}
    rows = (
        status_visible_items(user).filter(entity_id__in=entity_ids)
        .select_related('catalog').order_by('catalog__name', 'pk')
    )
    grouped = {}
    for it in rows:
        grouped.setdefault(it.entity_id, []).append(_chip(it))
    return grouped
