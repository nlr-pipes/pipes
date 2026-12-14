from django.db.models import Q
from django.urls import reverse

from pipes.assistant.helpers.format import link
from pipes.assistant.helpers.scope import (
    bound_objects_q, can_use_assistant_data, is_superuser, visible_entities,
)
from pipes.config.models import ConfigRecord

SEARCH_LIMIT = 20

_UPDATE_URL = {
    'catalog_model': 'mycatalog_model_config_record_update',
    'catalog_dataset': 'mycatalog_dataset_config_record_update',
}


def _accessible_configs(user, family):
    """Config records the user holds a role on (the record's own binding, as the Configs list does)."""
    if not can_use_assistant_data(user):
        return ConfigRecord.objects.none()
    qs = ConfigRecord.objects.filter(family=family)
    if is_superuser(user):
        return qs
    return qs.filter(bound_objects_q(user, ConfigRecord)).distinct()


def _config_url(cfg):
    return reverse(_UPDATE_URL.get(cfg.effective_context_kind, 'myproject_config_record_update'),
                   kwargs={'pk': cfg.pk})


def search_config_records(user, query="", family='default'):
    """Return config records the user can access, scoped to the family.

    The anchor is named only when the user can also see the anchor entity, so a
    config shared on its own never reveals a project the user has no role on."""
    qs = _accessible_configs(user, family)
    query = (query or '').strip()
    if query:
        qs = qs.filter(Q(name__icontains=query))
    records = list(qs.select_related('anchor').order_by('-updated_at', 'pk')[:SEARCH_LIMIT])
    if not records:
        return "No accessible config records found."

    anchors_by_kind = {}
    for cfg in records:
        if cfg.anchor_id:
            anchors_by_kind.setdefault(cfg.anchor.kind, set()).add(cfg.anchor_id)
    visible_anchor_ids = set()
    for kind, ids in anchors_by_kind.items():
        visible_anchor_ids |= set(
            visible_entities(user, family, kind).filter(pk__in=ids).values_list('pk', flat=True)
        )

    lines = []
    for cfg in records:
        anchor = '—'
        if cfg.anchor_id and cfg.anchor_id in visible_anchor_ids:
            anchor = cfg.anchor.name
        lines.append(
            f"- {link(_config_url(cfg), cfg.name)} (status={cfg.get_status_display()}, "
            f"kind={cfg.effective_context_kind or '—'}, anchor={anchor})"
        )
    return "\n".join(lines)
