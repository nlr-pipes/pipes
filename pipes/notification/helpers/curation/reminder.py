"""Curation reminder email (ADR 0024, ADR 0042, ADR 0044)."""
from collections.abc import Sequence

from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem, CatalogItemStatus
from pipes.family.utils import get_kind_label
from pipes.notification.helpers.curation.recipients import UNGROUPED_SECTION_LABEL, CuratorNotification
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup


def _item_display_name(item: CatalogItem) -> str:
    """Display name from the copy a curator sees (pending, else live):
    metadata.display_name -> metadata.name -> entity.name."""
    metadata = (item.pending_metadata if item.has_pending else item.live_metadata) or {}
    return metadata.get('display_name') or metadata.get('name') or item.entity.name


def _status_text(item: CatalogItem) -> str:
    """Status as the Manage page shows it (ADR 0029 §2): the status viewers
    see, plus the status of an update under review on a curated version."""
    text = CatalogItemStatus(item.display_status).label
    if item.pending_update_status:
        text += f', pending update: {CatalogItemStatus(item.pending_update_status).label}'
    return text


def _sender_name(request) -> str:
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return 'a catalog Admin'
    return ' '.join((user.get_full_name() or user.email).split())


def _build_sections_context(request, catalog: Catalog, notification: CuratorNotification) -> list[dict]:
    """Group `notification.items` by section label, ordering sections by the
    catalog's own `CatalogGroup` order (`order`, `name`) with "Ungrouped
    Items" always last, and items within each section alphabetically by
    display name."""
    sections_by_label: dict[str, dict] = {}
    for notify_item in notification.items:
        section = sections_by_label.setdefault(
            notify_item.section_label, {'label': notify_item.section_label, 'items': []}
        )
        item = notify_item.item
        entity = item.entity
        url_name = 'mycatalog_model_detail' if entity.kind == 'catalog_model' else 'mycatalog_dataset_detail'
        section['items'].append({
            'name': _item_display_name(item),
            'kind_label': get_kind_label(entity.family, entity.kind),
            'status_label': _status_text(item),
            'update_available': notify_item.reason == 'master_changed',
            'url': request.build_absolute_uri(reverse(url_name, kwargs={'pk': item.pk})),
        })

    group_order = {
        name: index
        for index, name in enumerate(
            CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name').values_list('name', flat=True)
        )
    }

    def _section_rank(section):
        label = section['label']
        if label == UNGROUPED_SECTION_LABEL:
            return (1, len(group_order))
        return (0, group_order.get(label, len(group_order)))

    sections = list(sections_by_label.values())
    for section in sections:
        section['items'].sort(key=lambda item: item['name'])
    sections.sort(key=_section_rank)
    return sections


def build_reminder_plans(request, catalog: Catalog, notifications: Sequence[CuratorNotification]) -> list[EmailPlan]:
    """One plan per curator (one message each, listing only their own items); a box per curator.

    A curator without an address gets no plan. The subject is one line (a newline in a header
    would make the send fail)."""
    plans = []
    for notification in notifications:
        address = (notification.user.email or '').strip()
        if not address:
            continue
        context = {
            'catalog': catalog,
            'sections': _build_sections_context(request, catalog, notification),
            'sender_name': _sender_name(request),
        }
        subject = ' '.join(render_to_string('notification/curation/reminder-subject.txt', context).split())
        body = render_to_string('notification/curation/reminder-body.txt', context)
        user = notification.user
        label = f'{user.get_full_name() or user.get_username()} ({address})'
        plans.append(EmailPlan(
            f'curator:{address.lower()}', subject, body, html=False,
            to=[RecipientGroup(f'curator:{address.lower()}', label, [address])]))
    return plans
