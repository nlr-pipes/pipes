"""Curator notification resolution logic (see ADR 0024 for catalog curator
email notifications).

`resolve_curator_notifications` is the single source of truth for figuring
out, for one Catalog, who the curators are (catalog-wide, per-CatalogGroup,
and ungrouped-scope) and which qualifying (pending or master-changed) items each
one should be told about. It mirrors the resolution pattern used by
`CatalogDetailView.get()` but collects curator *users* per scope rather
than checking a single viewer, then merges all three scopes into one
deduplicated per-curator notification.
"""
import logging
from dataclasses import dataclass, field

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.access.models import GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem, CatalogItemStatus, CatalogUngroupedScope
from pipes.family.utils import get_kind_label

logger = logging.getLogger(__name__)


@dataclass
class NotifyItem:
    """One qualifying item, tagged with the section it belongs to for email
    grouping (`CatalogGroup.name` or "Ungrouped Items")."""
    item: CatalogItem
    reason: str  # 'pending' | 'master_changed'
    section_label: str


@dataclass
class CuratorNotification:
    """One recipient's consolidated, deduplicated qualifying items."""
    user: User
    items: list[NotifyItem] = field(default_factory=list)

    @property
    def user_id(self):
        return self.user.pk


UNGROUPED_SECTION_LABEL = 'Ungrouped Items'


def _curators_for_resource(resource):
    """Return the list of distinct Users holding the Curator role via a
    GroupResourceBinding on `resource`, mirroring the
    GroupResourceBinding -> GroupMembership.filter(role__name='Curator')
    pattern used throughout pipes/catalog/utils.py."""
    ct = ContentType.objects.get_for_model(type(resource))
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk
    ).values_list('group_id', flat=True)
    # A deactivated account is never emailed.
    memberships = GroupMembership.objects.filter(
        group_id__in=group_ids, role__name='Curator', user__is_active=True,
    ).select_related('user')
    seen = {}
    for m in memberships:
        seen[m.user_id] = m.user
    return list(seen.values())


def _qualifying_items(catalog):
    """Non-archived per-catalog items needing curator attention, as
    (item, reason) pairs: 'pending' when a pending copy awaits curation,
    otherwise 'master_changed' when the master moved on since the copy was
    made. A fully curated item with neither does not qualify."""
    # lifecycle imports this module, so import it lazily.
    from pipes.catalog.helpers.lifecycle import master_changed

    items = CatalogItem.objects.filter(
        catalog=catalog, archived=False,
    ).select_related('entity', 'group').order_by('pk')
    result = []
    for item in items:
        if item.has_pending:
            result.append((item, 'pending'))
        elif master_changed(item):
            result.append((item, 'master_changed'))
    return result


def resolve_curator_notifications(
    catalog: Catalog, *, scope: CatalogGroup | CatalogUngroupedScope | None = None,
) -> list[CuratorNotification]:
    """Resolve curators and the qualifying items each should be notified
    about, merged and deduplicated per user. Recipients with zero items or a
    blank email are excluded.

    With `scope` omitted (None), this is catalog-wide: every curator
    (catalog-wide, per-CatalogGroup, and ungrouped-scope) is resolved, each
    scoped strictly to their own section's qualifying items (ADR 0024).

    With `scope` given as a specific CatalogGroup or CatalogUngroupedScope,
    only that one section's own curators (bound directly to that resource,
    never catalog-wide curators) and that section's own qualifying items are
    resolved (ADR 0024 §6)."""
    qualifying = _qualifying_items(catalog)

    notifications_by_user_id: dict[int, CuratorNotification] = {}
    seen_item_ids_by_user_id: dict[int, set] = {}

    def _add(user, item, reason, section_label):
        notification = notifications_by_user_id.setdefault(user.pk, CuratorNotification(user=user))
        seen = seen_item_ids_by_user_id.setdefault(user.pk, set())
        if item.pk in seen:
            return
        seen.add(item.pk)
        notification.items.append(NotifyItem(item=item, reason=reason, section_label=section_label))

    def _label(item):
        return item.group.name if item.group_id is not None else UNGROUPED_SECTION_LABEL

    if scope is not None:
        if isinstance(scope, CatalogGroup):
            scoped = [(i, r) for i, r in qualifying if i.group_id == scope.pk]
        else:
            scoped = [(i, r) for i, r in qualifying if i.group_id is None]
        for user in _curators_for_resource(scope):
            for item, reason in scoped:
                _add(user, item, reason, _label(item))
    else:
        for cg in CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name'):
            in_group = [(i, r) for i, r in qualifying if i.group_id == cg.pk]
            if not in_group:
                continue
            for user in _curators_for_resource(cg):
                for item, reason in in_group:
                    _add(user, item, reason, cg.name)

        ungrouped = [(i, r) for i, r in qualifying if i.group_id is None]
        if ungrouped:
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            if ungrouped_scope is not None:
                for user in _curators_for_resource(ungrouped_scope):
                    for item, reason in ungrouped:
                        _add(user, item, reason, UNGROUPED_SECTION_LABEL)

        for user in _curators_for_resource(catalog):
            for item, reason in qualifying:
                _add(user, item, reason, _label(item))

    notifications = [
        n for n in notifications_by_user_id.values()
        if n.items and n.user.email
    ]
    notifications.sort(key=lambda n: n.user.email)
    return notifications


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


def send_notification_email(request, catalog: Catalog, notification: CuratorNotification) -> bool:
    """Render and send one curator notification email. Returns True on
    success, False on any exception anywhere in this function — context
    building, template rendering, or the send itself (caught and logged,
    never raised) — a single recipient's delivery failure must not abort
    notifying the rest of the catalog's curators."""
    try:
        context = {
            'catalog': catalog,
            'sections': _build_sections_context(request, catalog, notification),
            'sender_name': _sender_name(request),
        }
        # One line: a newline in a header would make the send fail.
        subject = ' '.join(render_to_string('catalog-curation-notify-email-subject.txt', context).split())
        body = render_to_string('catalog-curation-notify-email-body.txt', context)
        # The PIPES team is BCC'd on every reminder, as on the public-approval email.
        bcc = [settings.PIPES_TEAM_EMAIL] if settings.PIPES_TEAM_EMAIL else []
        EmailMessage(subject, body, None, [notification.user.email], bcc=bcc).send()
        return True
    except Exception:
        logger.exception(
            'Failed to send curation notification email to user %s for catalog %s',
            notification.user_id, catalog.pk,
        )
        return False


def section_qualifying_count(catalog: Catalog, scope: CatalogGroup | CatalogUngroupedScope) -> int:
    """Number of qualifying items in one section (a CatalogGroup, or the
    ungrouped scope, saved or not), whether or not anyone would be emailed
    about them — lets the preview tell "nothing to curate" apart from
    "items waiting, but no Curator to remind"."""
    if isinstance(scope, CatalogGroup):
        return sum(1 for item, _ in _qualifying_items(catalog) if item.group_id == scope.pk)
    return sum(1 for item, _ in _qualifying_items(catalog) if item.group_id is None)


def section_count(notifications: list[CuratorNotification]) -> int:
    """Count of distinct sections (by label) with >=1 qualifying item across
    the whole catalog (not per-recipient) — used for the modal's "across N
    groups" number."""
    labels = set()
    for notification in notifications:
        for notify_item in notification.items:
            labels.add(notify_item.section_label)
    return len(labels)
