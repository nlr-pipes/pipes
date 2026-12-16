"""Curation reminder email (ADR 0024, ADR 0042)."""
from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem, CatalogItemStatus
from pipes.family.utils import get_kind_label
from pipes.notification.helpers.recipients import UNGROUPED_SECTION_LABEL, CuratorNotification
from pipes.notification.helpers.sender import fail_safe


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


@fail_safe(lambda request, catalog, notification: (
    f'curation notification email (user={notification.user_id}, catalog={catalog.pk})'))
def send_notification_email(request, catalog: Catalog, notification: CuratorNotification) -> bool:
    """Render and send one curator notification email. Returns True on
    success. `fail_safe` turns any exception (context building, template
    rendering, the send) into a logged False, so one recipient's delivery
    failure cannot abort notifying the rest of the catalog's curators."""
    context = {
        'catalog': catalog,
        'sections': _build_sections_context(request, catalog, notification),
        'sender_name': _sender_name(request),
    }
    # One line: a newline in a header would make the send fail.
    subject = ' '.join(render_to_string('notification/emails/curation-reminder-subject.txt', context).split())
    body = render_to_string('notification/emails/curation-reminder-body.txt', context)
    # The PIPES team is BCC'd on every reminder, as on the public-approval email.
    bcc = [settings.PIPES_TEAM_EMAIL] if settings.PIPES_TEAM_EMAIL else []
    EmailMessage(subject, body, None, [notification.user.email], bcc=bcc).send()
    return True
