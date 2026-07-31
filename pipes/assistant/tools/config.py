from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord


def _accessible_config_pks(user):
    if user.is_superuser:
        return None  # no filter needed
    ct = ContentType.objects.get_for_model(ConfigRecord)
    urb_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    user_group_ids = GroupMembership.objects.filter(
        user=user,
    ).values_list('group_id', flat=True)
    grb_ids = GroupResourceBinding.objects.filter(
        group_id__in=user_group_ids,
        content_type=ct,
    ).values_list('object_id', flat=True)
    return set(list(urb_ids) + list(grb_ids))


def search_config_records(user, query="", family='default'):
    """Return ConfigRecords the user can access (via URB or group GRB), scoped to family."""
    accessible_pks = _accessible_config_pks(user)
    if accessible_pks is None:
        qs = ConfigRecord.objects.filter(family=family)
    else:
        qs = ConfigRecord.objects.filter(pk__in=accessible_pks, family=family)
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
