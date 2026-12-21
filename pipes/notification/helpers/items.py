"""Links and names of catalog items used in every email (ADR 0043)."""
from django.urls import reverse


def item_detail_url(request, item) -> str:
    """Absolute URL of the item's page in its catalog; a placeholder for an item not saved yet (preview)."""
    if item.pk is None:
        return '(the link to the item appears once it is submitted)'
    name = 'mycatalog_model_detail' if item.entity.kind == 'catalog_model' else 'mycatalog_dataset_detail'
    return request.build_absolute_uri(reverse(name, kwargs={'pk': item.pk}))


def item_display_name(item) -> str:
    """Name shown in emails: pending metadata when there is a pending copy, else live."""
    metadata = item.pending_metadata if item.has_pending else item.live_metadata
    metadata = metadata if isinstance(metadata, dict) else {}
    return metadata.get('display_name') or metadata.get('name') or item.entity.name
