from dataclasses import dataclass

from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content

_DEFAULT_KEYS = {'catalog_model': 'catalog_models', 'catalog_dataset': 'catalog_datasets'}
_GSC_KEYS = {'catalog_model': 'tools', 'catalog_dataset': 'datasets'}


@dataclass
class ExtractionResult:
    names: list[str]
    parse_failed: bool


def extract_model_names(record: ConfigRecord, kind: str) -> ExtractionResult:
    """Best-effort extraction of model/dataset display names from a ConfigRecord's
    raw, unvalidated content. `names` is always non-empty, falling back to
    [record.name] on any parse failure or when no valid entries are found.
    `parse_failed` is True only when the content itself failed to parse —
    not for a legitimately empty/missing-key draft."""
    try:
        data, errors = parse_config_content(record.data or '', record.format)
    except Exception:
        return ExtractionResult([record.name], parse_failed=True)
    if errors:
        return ExtractionResult([record.name], parse_failed=True)
    if not isinstance(data, dict):
        return ExtractionResult([record.name], parse_failed=False)

    keys = (_DEFAULT_KEYS[kind], _GSC_KEYS[kind])
    entries = next((data[key] for key in keys if isinstance(data.get(key), list)), [])

    names = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get('display_name') or entry.get('name')
        if isinstance(name, str) and name:
            names.append(name)

    if not names:
        return ExtractionResult([record.name], parse_failed=False)
    return ExtractionResult(names, parse_failed=False)


DRAFT_PAGE_PARAM = 'draft_page'
DRAFT_PAGE_SIZE = 15


def configs_in_flight(user, context_kind, params):
    """One page of the viewer's draft/validated configs of `context_kind` (newest first), as
    (rows, page). Paging is by config record, so a config naming several models stays whole;
    only the records on the page are parsed. `params` is the current query as a dict."""
    from django.contrib.contenttypes.models import ContentType
    from django.db.models import Q

    from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
    from pipes.access.utils import user_has_role_on_object
    from pipes.catalog.helpers.list_entries import paginate

    ct_config = ContentType.objects.get_for_model(ConfigRecord)
    base = ConfigRecord.objects.filter(
        context_kind=context_kind,
        status__in=[ConfigRecord.Status.DRAFT, ConfigRecord.Status.VALIDATED],
    )
    if not user.is_superuser:
        urb_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct_config,
        ).values_list('object_id', flat=True)
        user_group_ids = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            group_id__in=user_group_ids, content_type=ct_config,
        ).values_list('object_id', flat=True)
        base = base.filter(Q(pk__in=urb_ids) | Q(pk__in=grb_ids))
    pks = list(base.distinct().order_by('-created_at', '-pk').values_list('pk', flat=True))
    page = paginate(pks, params, page_param=DRAFT_PAGE_PARAM, page_size=DRAFT_PAGE_SIZE)
    records = {r.pk: r for r in ConfigRecord.objects.filter(pk__in=page['items'])}
    rows = []
    for pk in page['items']:
        record = records[pk]
        extraction = extract_model_names(record, context_kind)
        rows.append({
            'config': record,
            'model_names': extraction.names,
            'parse_failed': extraction.parse_failed,
            'can_edit': user.is_superuser or user_has_role_on_object(user, record, min_level=2),
        })
    return rows, page
