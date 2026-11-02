"""Curator notification resolution logic (see ADR for catalog curator email
notifications).

`resolve_curator_notifications` is the single source of truth for figuring
out, for one Catalog, who the curators are (catalog-wide, per-CatalogGroup,
and ungrouped-scope) and which qualifying (not-yet-fully-curated) items each
one should be told about. It mirrors the resolution pattern used by
`CatalogCurationView.get()` but collects curator *users* per scope rather
than checking a single viewer, then merges all three scopes into one
deduplicated per-curator notification.
"""
from dataclasses import dataclass, field

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogUngroupedScope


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
    approved-for-public when `require_public_approval` is True."""
    statuses = [CatalogCurationItem.Status.UNCURATED, CatalogCurationItem.Status.IN_CURATION]
    qs = CatalogCurationItem.objects.filter(
        catalog=catalog, status__in=statuses,
    ).select_related('item__entity', 'item__entity_version')
    if require_public_approval:
        approval_qs = CatalogCurationItem.objects.filter(
            catalog=catalog, status=CatalogCurationItem.Status.CURATED, approved_public=False,
        ).select_related('item__entity', 'item__entity_version')
        return {c.item_id: c for c in qs} | {c.item_id: c for c in approval_qs}
    return {c.item_id: c for c in qs}


def resolve_curator_notifications(catalog: Catalog, require_public_approval: bool) -> list[CuratorNotification]:
    """Resolve, for `catalog`, every curator (catalog-wide, per-CatalogGroup,
    and ungrouped-scope) and the qualifying items each should be notified
    about, merged and deduplicated per user. Recipients with zero items or a
    blank email are excluded."""
    curation_items_by_item_id = _qualifying_curation_items(catalog, require_public_approval)

    catalog_groups = list(CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name'))

    group_item_ids_by_group_pk: dict[int, set] = {
        cg.pk: set(cg.items.values_list('pk', flat=True)) for cg in catalog_groups
    }
    grouped_item_ids = set().union(*group_item_ids_by_group_pk.values()) if catalog_groups else set()
    # First group (by order, name) an item belongs to is used as its section
    # label for a catalog-wide curator's notification email.
    group_label_by_item_id: dict[int, str] = {}
    for cg in catalog_groups:
        for item_id in group_item_ids_by_group_pk[cg.pk]:
            group_label_by_item_id.setdefault(item_id, cg.name)

    notifications_by_user_id: dict[int, CuratorNotification] = {}
    seen_item_ids_by_user_id: dict[int, set] = {}

    def _add(user, curation_item, section_label):
        notification = notifications_by_user_id.setdefault(user.pk, CuratorNotification(user=user))
        seen = seen_item_ids_by_user_id.setdefault(user.pk, set())
        if curation_item.item_id in seen:
            return
        seen.add(curation_item.item_id)
        notification.items.append(NotifyItem(curation_item=curation_item, section_label=section_label))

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
    # grouped item), independent of whether a CatalogUngroupedScope row has
    # ever been persisted.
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


def section_count(notifications: list[CuratorNotification]) -> int:
    """Count of distinct sections (by label) with >=1 qualifying item across
    the whole catalog (not per-recipient) — used for the modal's "across N
    groups" number."""
    labels = set()
    for notification in notifications:
        for notify_item in notification.items:
            labels.add(notify_item.section_label)
    return len(labels)
