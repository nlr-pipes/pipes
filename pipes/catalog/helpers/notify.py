"""Curator notification resolution logic (see ADR 0024 for catalog curator
email notifications).

`resolve_curator_notifications` is the single source of truth for figuring
out, for one Catalog, who the curators are (catalog-wide, per-CatalogGroup,
and ungrouped-scope) and which qualifying (not-yet-fully-curated) items each
one should be told about. It mirrors the resolution pattern used by
`CatalogDetailView.get()` but collects curator *users* per scope rather
than checking a single viewer, then merges all three scopes into one
deduplicated per-curator notification.
"""
import logging
from dataclasses import dataclass, field

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.access.models import GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogUngroupedScope
from pipes.family.utils import get_kind_label

logger = logging.getLogger(__name__)


@dataclass
class NotifyItem:
    """One qualifying item, tagged with the section it belongs to for email
    grouping (`CatalogGroup.name` or "Ungrouped Items")."""
    curation_item: CatalogCurationItem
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
    memberships = GroupMembership.objects.filter(
        group_id__in=group_ids, role__name='Curator'
    ).select_related('user')
    seen = {}
    for m in memberships:
        seen[m.user_id] = m.user
    return list(seen.values())


def _qualifying_curation_items(catalog, require_public_approval):
    """CatalogCurationItem rows for `catalog` that still need curator
    attention: always uncurated/in_curation, plus curated-but-not-yet-
    approved-for-public when `require_public_approval` is True.
    approved_public is global to the item (CatalogItem.approved_public), not
    per-catalog."""
    statuses = [CatalogCurationItem.Status.UNCURATED, CatalogCurationItem.Status.IN_CURATION]
    qs = CatalogCurationItem.objects.filter(
        catalog=catalog, status__in=statuses,
    ).select_related('item__entity', 'item__entity_version')
    if require_public_approval:
        approval_qs = CatalogCurationItem.objects.filter(
            catalog=catalog, status=CatalogCurationItem.Status.CURATED, item__approved_public=False,
        ).select_related('item__entity', 'item__entity_version')
        return {c.item_id: c for c in qs} | {c.item_id: c for c in approval_qs}
    return {c.item_id: c for c in qs}


def resolve_curator_notifications(
    catalog: Catalog, require_public_approval: bool, *, scope: CatalogGroup | CatalogUngroupedScope | None = None,
) -> list[CuratorNotification]:
    """Resolve curators and the qualifying items each should be notified
    about, merged and deduplicated per user. Recipients with zero items or a
    blank email are excluded.

    With `scope` omitted (None), this is catalog-wide: every curator
    (catalog-wide, per-CatalogGroup, and ungrouped-scope) is resolved, each
    scoped strictly to their own section's qualifying items, mirroring the
    page's own three-scope curation permission model (ADR 0024).

    With `scope` given as a specific CatalogGroup or CatalogUngroupedScope,
    only that one section's own curators (bound directly to that resource,
    never catalog-wide curators) and that section's own qualifying items are
    resolved — used by the per-section "Send curators email notification"
    button (ADR 0024 §6) so a group's notify action never reaches curators
    or items outside that group."""
    curation_items_by_item_id = _qualifying_curation_items(catalog, require_public_approval)

    notifications_by_user_id: dict[int, CuratorNotification] = {}
    seen_item_ids_by_user_id: dict[int, set] = {}

    def _add(user, curation_item, section_label):
        notification = notifications_by_user_id.setdefault(user.pk, CuratorNotification(user=user))
        seen = seen_item_ids_by_user_id.setdefault(user.pk, set())
        if curation_item.item_id in seen:
            return
        seen.add(curation_item.item_id)
        notification.items.append(NotifyItem(curation_item=curation_item, section_label=section_label))

    if scope is not None:
        if isinstance(scope, CatalogGroup):
            qualifying_ids = [
                i for i in scope.items.values_list('pk', flat=True) if i in curation_items_by_item_id
            ]
            section_label = scope.name
        else:
            grouped_item_ids = set(
                CatalogGroup.objects.filter(catalog=catalog).values_list('items__pk', flat=True)
            )
            qualifying_ids = [i for i in curation_items_by_item_id if i not in grouped_item_ids]
            section_label = UNGROUPED_SECTION_LABEL
        for user in _curators_for_resource(scope):
            for item_id in qualifying_ids:
                _add(user, curation_items_by_item_id[item_id], section_label)
    else:
        catalog_groups = list(CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name'))

        group_item_ids_by_group_pk: dict[int, set] = {
            cg.pk: set(cg.items.values_list('pk', flat=True)) for cg in catalog_groups
        }
        grouped_item_ids = set().union(*group_item_ids_by_group_pk.values()) if catalog_groups else set()
        # First group (by order, name) an item belongs to is used as its
        # section label for a catalog-wide curator's notification email.
        group_label_by_item_id: dict[int, str] = {}
        for cg in catalog_groups:
            for item_id in group_item_ids_by_group_pk[cg.pk]:
                group_label_by_item_id.setdefault(item_id, cg.name)

        # Per-CatalogGroup curators -> that group's own qualifying items only.
        for cg in catalog_groups:
            qualifying_ids = [
                i for i in group_item_ids_by_group_pk[cg.pk] if i in curation_items_by_item_id
            ]
            if not qualifying_ids:
                continue
            for user in _curators_for_resource(cg):
                for item_id in qualifying_ids:
                    _add(user, curation_items_by_item_id[item_id], cg.name)

        # Ungrouped-scope curators -> only the ungrouped qualifying items.
        # Items are resolved directly (catalog's qualifying items minus any
        # grouped item), independent of whether a CatalogUngroupedScope row
        # has ever been persisted.
        ungrouped_ids = [i for i in curation_items_by_item_id if i not in grouped_item_ids]
        if ungrouped_ids:
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            if ungrouped_scope is not None:
                for user in _curators_for_resource(ungrouped_scope):
                    for item_id in ungrouped_ids:
                        _add(user, curation_items_by_item_id[item_id], UNGROUPED_SECTION_LABEL)

        # Catalog-wide curators -> every qualifying item across all sections.
        for user in _curators_for_resource(catalog):
            for item_id, curation_item in curation_items_by_item_id.items():
                section_label = group_label_by_item_id.get(item_id, UNGROUPED_SECTION_LABEL)
                _add(user, curation_item, section_label)

    notifications = [
        n for n in notifications_by_user_id.values()
        if n.items and n.user.email
    ]
    notifications.sort(key=lambda n: n.user.email)
    return notifications


def _item_display_name(curation_item: CatalogCurationItem) -> str:
    """Resolve an item's display name the same way the catalog Manage page
    template does: metadata.display_name -> metadata.name -> entity.name."""
    metadata = curation_item.item.entity_version.metadata or {}
    return metadata.get('display_name') or metadata.get('name') or curation_item.item.entity.name


def _build_sections_context(request, catalog: Catalog, notification: CuratorNotification) -> list[dict]:
    """Group `notification.items` by section label, ordering sections by the
    catalog's own `CatalogGroup` order (`order`, `name`) with "Ungrouped
    Items" always last — matching the catalog Manage page's own group-then-
    ungrouped ordering — and items within each section alphabetically by
    display name. Renders each item's kind label, status label, and absolute
    curate URL for the email template."""
    sections_by_label: dict[str, dict] = {}
    for notify_item in notification.items:
        section = sections_by_label.setdefault(
            notify_item.section_label, {'label': notify_item.section_label, 'items': []}
        )
        curation_item = notify_item.curation_item
        entity = curation_item.item.entity
        section['items'].append({
            'name': _item_display_name(curation_item),
            'kind_label': get_kind_label(entity.family, entity.kind),
            'status_label': CatalogCurationItem.Status(curation_item.status).label,
            'url': request.build_absolute_uri(
                reverse('catalog_item_curate', args=[catalog.pk, curation_item.item.pk])
            ),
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


def send_notification_email(
    request, catalog: Catalog, notification: CuratorNotification, require_public_approval: bool
) -> bool:
    """Render and send one curator notification email. Returns True on
    success, False on any exception anywhere in this function — context
    building, template rendering, or send_mail itself (caught and logged,
    never raised) — a single recipient's delivery failure must not abort
    notifying the rest of the catalog's curators."""
    try:
        context = {
            'catalog': catalog,
            'require_public_approval': require_public_approval,
            'sections': _build_sections_context(request, catalog, notification),
        }
        subject = render_to_string('catalog-curation-notify-email-subject.txt', context).strip()
        body = render_to_string('catalog-curation-notify-email-body.txt', context)
        send_mail(subject, body, None, [notification.user.email])
        return True
    except Exception:
        logger.exception(
            'Failed to send curation notification email to user %s for catalog %s',
            notification.user_id, catalog.pk,
        )
        return False


def section_count(notifications: list[CuratorNotification]) -> int:
    """Count of distinct sections (by label) with >=1 qualifying item across
    the whole catalog (not per-recipient) — used for the modal's "across N
    groups" number."""
    labels = set()
    for notification in notifications:
        for notify_item in notification.items:
            labels.add(notify_item.section_label)
    return len(labels)
