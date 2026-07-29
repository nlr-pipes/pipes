from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity


def _accessible_anchor_pks(user):
    if user.is_superuser:
        return Entity.objects.values_list('pk', flat=True)
    ct = ContentType.objects.get_for_model(Entity)
    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    via_group = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    return list(set(list(direct) + list(via_group)))


def search_config_records(user, query="", family='default'):
    """Return ConfigRecords whose anchor entity the user can access, scoped to family."""
    anchor_pks = _accessible_anchor_pks(user)
    qs = ConfigRecord.objects.filter(anchor_id__in=anchor_pks, family=family)
    if query:
        qs = qs.filter(name__icontains=query)
    if not qs.exists():
        return "No accessible config records found."
    lines = []
    for cfg in qs[:20]:
        anchor_name = cfg.anchor.name if cfg.anchor_id else '—'
        lines.append(
            f"- {cfg.name} (status={cfg.status}, kind={cfg.effective_context_kind}, anchor={anchor_name})"
        )
    return "\n".join(lines)
