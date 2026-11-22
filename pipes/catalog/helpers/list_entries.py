"""Row building for the Models / Datasets list pages (ADR 0029 §9).

Logged-in viewers get one row per master with a status chip per visible catalog
copy; anonymous visitors get one row per public catalog copy. Metadata shown and
searched is the master's (for Entity-bound viewers) or a visible copy's *live*
metadata. Pending content never reaches these rows.
"""
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.catalog.helpers.visibility import (
    catalog_chips_by_entity, live_items, visible_masters,
)
from pipes.domain.models import Entity, EntityVersion

URL_NAMES = {
    'catalog_model': ('mycatalog_model_master', 'mycatalog_model_detail'),
    'catalog_dataset': ('mycatalog_dataset_master', 'mycatalog_dataset_detail'),
}


def _bound_entity_ids(user, entity_ids):
    """Entity pks (of `entity_ids`) the user holds an Entity binding on; two queries."""
    ct = ContentType.objects.get_for_model(Entity)
    urb = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id__in=entity_ids).values_list('object_id', flat=True)
    grb = GroupResourceBinding.objects.filter(
        content_type=ct, object_id__in=entity_ids, group__memberships__user=user,
    ).values_list('object_id', flat=True)
    return set(urb) | set(grb)


def _anonymous_entries(user, kind):
    entries = list(live_items(user, kind).select_related('catalog', 'entity'))
    detail_name = URL_NAMES[kind][1]
    for entry in entries:
        entry.meta = entry.live_metadata or {}
        entry.display_name = entry.meta.get('display_name') or entry.meta.get('name') or entry.entity.name
        entry.link_url = reverse(detail_name, args=[entry.pk])
        entry.chips = []
    return entries


def _logged_in_entries(user, kind):
    master_name, detail_name = URL_NAMES[kind]
    entities = list(visible_masters(user, kind))
    entity_ids = [e.pk for e in entities]
    chips_by_entity = catalog_chips_by_entity(entities, user)
    master_meta = {
        v.entity_id: v.metadata
        for v in EntityVersion.objects.filter(entity_id__in=entity_ids, is_current=True)
    }
    bound = (
        set(entity_ids) if user.is_superuser else _bound_entity_ids(user, entity_ids)
    )
    live_by_entity = {}
    for it in live_items(user, kind).filter(entity_id__in=entity_ids).select_related('catalog') \
            .order_by('catalog__name', 'pk'):
        live_by_entity.setdefault(it.entity_id, it.live_metadata)

    for entity in entities:
        chips = chips_by_entity.get(entity.pk, [])
        if entity.pk in bound:
            meta = master_meta.get(entity.pk) or {}
            entity.link_url = reverse(master_name, args=[entity.pk])
        else:
            meta = live_by_entity.get(entity.pk) or {}
            if len(chips) == 1:
                entity.link_url = reverse(detail_name, args=[chips[0]['item_id']])
            else:
                entity.link_url = reverse(master_name, args=[entity.pk])
        entity.meta = meta
        entity.display_name = meta.get('display_name') or meta.get('name') or entity.name
        entity.chips = chips
        entity.approved_public = any(c['approved_public'] for c in chips)
    return entities


def build_list_entries(user, kind, filter_key, active_filter, q):
    """Return (entries, all_filter_values, total_count). `filter_key` is the
    metadata key behind the page's filter pills ('type' or 'data_format')."""
    entries = (
        _logged_in_entries(user, kind) if user.is_authenticated
        else _anonymous_entries(user, kind)
    )
    all_values = sorted({e.meta.get(filter_key) for e in entries if e.meta.get(filter_key)})
    total_count = len(entries)
    if active_filter:
        entries = [e for e in entries if e.meta.get(filter_key) == active_filter]
    if q:
        q_lower = q.lower()
        entries = [e for e in entries if q_lower in str(e.meta).lower()]
    entries = sorted(entries, key=lambda e: (e.display_name or '').lower())
    return entries, all_values, total_count
