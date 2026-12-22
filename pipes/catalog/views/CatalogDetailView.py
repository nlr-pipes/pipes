from collections import defaultdict
from urllib.parse import urlencode

from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import master_changed
from pipes.catalog.helpers.utils import (
    build_catalog_record_info,
    get_visible_catalogs,
    item_sort_key,
    section_notify_context,
    user_can_curate,
    user_can_curate_any_scope,
    user_can_curate_group,
    user_can_curate_ungrouped,
)
from pipes.catalog.helpers.visibility import (
    archived_items,
    bound_entity_ids,
    is_catalog_admin,
    status_visible_items,
    visible_masters,
)
from pipes.catalog.models import CatalogGroup, CatalogItem, CatalogItemStatus, CatalogUngroupedScope
from pipes.catalog.views.CatalogCommentAddView import _catalog_comments_context
from pipes.domain.models import EntityVersion
from pipes.family.utils import get_kind_label
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.plan import CHOOSE, recipient_mode

S = CatalogItemStatus

# Overview keys, in display order. Each is also a valid `?stage=` value.
OVERVIEW_KEYS = (
    'uncurated', 'in_curation', 'published',
    'approved_public', 'archived', 'master_changed',
)
OVERVIEW_LABELS = {
    'uncurated': S.UNCURATED.label,
    'in_curation': S.IN_CURATION.label,
    'published': S.PUBLISHED.label,
    'approved_public': 'Approved Public',
    'archived': 'Archived',
    'master_changed': 'Master changed',
}
CATALOG_KINDS = ('catalog_model', 'catalog_dataset')
DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}
ITEM_RELATED = ('entity', 'group', 'curated_by', 'published_by')


def _query(**params):
    return '?' + urlencode({k: v for k, v in params.items() if v})


class _CardLookups:
    """Per-request lookups shared by every card, so the page's query count
    does not grow with the number of cards: the masters' current metadata
    fingerprints (one query) and one kind label per (family, kind)."""

    def __init__(self, items):
        entity_ids = {i.entity_id for i in items}
        self.master_fps = {
            entity_id: metadata_fingerprint(metadata)
            for entity_id, metadata in EntityVersion.objects.filter(
                entity_id__in=entity_ids, is_current=True,
            ).values_list('entity_id', 'metadata')
        }
        self._labels = {}

    def kind_label(self, entity):
        key = (entity.family, entity.kind)
        if key not in self._labels:
            self._labels[key] = get_kind_label(entity.family, entity.kind)
        return self._labels[key]

    def master_changed(self, item):
        fp = self.master_fps.get(item.entity_id)
        # A master with no current version has nothing to compare against.
        return fp is not None and master_changed(item, master_fingerprint=fp)


def _annotate(item, see_pending, lookups):
    """Card fields. `card_meta` is the live copy when there is one, the pending
    copy only for a viewer who passes can_see_pending, else {} (the card then
    shows the entity name and stage only, ADR 0029 §8)."""
    if item.has_live:
        item.card_meta = item.live_metadata or {}
    elif see_pending:
        item.card_meta = item.pending_metadata or {}
    else:
        item.card_meta = {}
    # Same rule as the metadata: the live logo, else the pending one for a viewer who sees pending.
    item.card_logo = item.live_logo or (item.pending_logo if see_pending and not item.has_live else None) or None
    item.card_name = (item.card_meta.get('display_name') or item.card_meta.get('name')
                      or item.entity.name)
    # The notice is curator work, shown only where pending content is visible
    # (as on the item page); master_changed() is False for a retired master.
    item.master_changed = bool(see_pending and not item.archived and lookups.master_changed(item))
    item.kind_label = lookups.kind_label(item.entity)
    item.detail_url = reverse(
        DETAIL_URL_NAMES.get(item.entity.kind, 'mycatalog_model_detail'), args=[item.pk])
    return item


def _section_key(item):
    return 'ungrouped' if item.group_id is None else str(item.group_id)


def _matches_stage(item, stage):
    if stage is None:
        return True
    if stage in S.values:
        return stage in _item_stages(item)
    if stage == 'approved_public':
        return item.approved_public
    if stage == 'master_changed':
        return item.master_changed
    return False  # 'archived': the section grids hold no archived items


def _item_stages(item):
    """Curation stages an item counts under: the status viewers see, plus the
    status of an update under review. An item with a curated version and a
    pending update counts as Published and as its pending stage."""
    stages = {item.display_status}
    if item.pending_update_status:
        stages.add(item.pending_update_status)
    return stages


def _overview(items, archived):
    counts = dict.fromkeys(OVERVIEW_KEYS, 0)
    for item in items:
        for status in _item_stages(item):
            counts[status] += 1
        if item.approved_public:
            counts['approved_public'] += 1
        if item.master_changed:
            counts['master_changed'] += 1
    counts['archived'] = len(archived)
    return counts


def _add_picker_masters(user, catalog, lookups):
    """Active masters the Admin has an Entity binding on (ADR 0029 §7), minus
    those with any row in this catalog (archived included, since a second row
    for the same entity is refused)."""
    in_catalog = CatalogItem.objects.filter(catalog=catalog).values('entity_id')
    masters = []
    for kind in CATALOG_KINDS:
        candidates = list(visible_masters(user, kind).filter(is_active=True)
                          .exclude(pk__in=in_catalog).order_by('name', 'pk'))
        if not user.is_superuser:
            bound = bound_entity_ids(user, [e.pk for e in candidates])
            candidates = [e for e in candidates if e.pk in bound]
        # One query for every candidate's current metadata (the contacts column).
        metadata = dict(EntityVersion.objects.filter(
            entity_id__in=[e.pk for e in candidates], is_current=True,
        ).values_list('entity_id', 'metadata'))
        for entity in candidates:
            entity.kind_label = lookups.kind_label(entity)
            entity.contacts = item_contacts(metadata.get(entity.pk))
            masters.append(entity)
    return masters


class CatalogDetailView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        user = request.user

        is_admin = is_catalog_admin(user, catalog)
        # Curator or Admin on the Catalog itself (ADR 0029 §7).
        is_catalog_wide_curator = user_can_curate(user, catalog)
        is_curator = is_admin or is_catalog_wide_curator or user_can_curate_any_scope(user, catalog)
        is_viewer_only = not is_admin and not is_curator

        stage = request.GET.get('stage')
        if stage not in OVERVIEW_KEYS:
            stage = None

        # Three visibility tiers:
        #   - admin: every section, every non-archived item, pending included.
        #   - a non-admin curator: only the section(s) they curate (others are
        #     omitted entirely), with every item there, pending included.
        #   - a plain viewer: every section read-only, each limited to
        #     status_visible_items (live copies, plus status-only rows when
        #     RBAC-bound), never pending content.
        # Within a section, can_see_pending(user, item) is exactly
        # `is_admin or section can_curate` (the item's curate scope is its
        # section), so it is computed once per section.
        rows = list(
            CatalogItem.objects.filter(catalog=catalog, archived=False)
            .select_related(*ITEM_RELATED)
        )
        rows.sort(key=item_sort_key)  # same order as Browse
        if is_viewer_only:
            visible_ids = set(
                status_visible_items(user, catalog=catalog).values_list('pk', flat=True))
            rows = [i for i in rows if i.pk in visible_ids]
        rows_by_group = defaultdict(list)
        for item in rows:
            rows_by_group[item.group_id].append(item)
        archived_rows = sorted(archived_items(user, catalog).select_related(*ITEM_RELATED),
                               key=item_sort_key)
        lookups = _CardLookups(rows + archived_rows)
        # Section key -> can_see_pending for that section's items.
        section_sees_pending = {}

        groups = list(CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name'))
        sections = []  # (section key, can_curate, items) for every visible section
        groups_with_items = []
        for group in groups:
            can_curate = is_catalog_wide_curator or user_can_curate_group(user, group)
            if not (is_admin or can_curate or is_viewer_only):
                continue
            see_pending = is_admin or can_curate
            section_sees_pending[str(group.pk)] = see_pending
            items = [_annotate(i, see_pending, lookups) for i in rows_by_group.get(group.pk, [])]
            sections.append((str(group.pk), items))
            gw = {'group': group, 'items': items, 'can_curate': can_curate,
                  'assign_input_name': f'group_{group.pk}_items'}
            if is_admin or can_curate:
                gw['access'] = collaborators_context(
                    request, group,
                    add_url_name='catalog_group_access_group_add',
                    revoke_url_name='catalog_group_access_group_revoke',
                    add_url_prefix_args=[catalog.pk],
                    revoke_url_prefix_args=[catalog.pk],
                    create_url_name='catalog_group_access_group_create',
                    member_add_url_name='catalog_group_access_group_member_add',
                    member_remove_url_name='catalog_group_access_group_member_remove',
                    member_role_update_url_name='catalog_group_access_group_member_role_update',
                    invite_create_url_name='catalog_group_access_group_invite_create',
                    invite_send_url_name='catalog_group_access_group_invite_send',
                    invite_revoke_url_name='catalog_group_access_group_invite_revoke',
                    invite_update_url_name='catalog_group_access_group_invite_update',
                )
                gw['access']['is_admin'] = is_admin
                gw['access'].update(section_notify_context(catalog, group))
            groups_with_items.append(gw)

        ungrouped_can_curate = is_catalog_wide_curator or user_can_curate_ungrouped(user, catalog)
        # A scoped curator with no grant on Ungrouped never sees that section;
        # a plain viewer does, read-only.
        ungrouped_visible = is_admin or ungrouped_can_curate or is_viewer_only
        ungrouped_items = []
        if ungrouped_visible:
            see_pending = is_admin or ungrouped_can_curate
            section_sees_pending['ungrouped'] = see_pending
            ungrouped_items = [_annotate(i, see_pending, lookups) for i in rows_by_group.get(None, [])]
            sections.append(('ungrouped', ungrouped_items))
        # Rows whose group belongs to no section here (a group from another
        # catalog, which every write path refuses) are never shown.

        # archived_items() returns every archived row to any curator of the
        # catalog; keep only rows in a section this viewer is shown, so a
        # scoped curator never sees another section's archived items.
        # can_see_pending(user, item) for an archived row is its section's value.
        section_keys = {key for key, _ in sections}
        archived = [
            _annotate(i, section_sees_pending[_section_key(i)], lookups)
            for i in archived_rows
            if _section_key(i) in section_keys
        ]
        section_rows = [i for _, items in sections for i in items]
        overview = _overview(section_rows, archived)
        total_items = len(section_rows)

        section_filter = request.GET.get('section')
        if section_filter != 'all' and section_filter not in section_keys:
            section_filter = None

        def section_shown(key):
            return section_filter in (None, 'all') or section_filter == key

        card_items = []
        for gw in groups_with_items:
            gw['displayed'] = section_shown(str(gw['group'].pk))
            gw['items'] = [i for i in gw['items'] if _matches_stage(i, stage)]
            if gw['displayed']:
                card_items.extend(gw['items'])
        ungrouped_displayed = ungrouped_visible and section_shown('ungrouped')
        ungrouped_items = [i for i in ungrouped_items if _matches_stage(i, stage)]
        if ungrouped_displayed:
            card_items.extend(ungrouped_items)

        can_see_archived = is_admin or is_curator
        archived_shown = [
            i for i in archived
            if stage in (None, 'archived')
            and section_shown(_section_key(i))
        ]

        stage_tiles = [
            {
                'key': key,
                'label': OVERVIEW_LABELS[key],
                'count': overview[key],
                'url': _query(stage=key, section=section_filter),
                'active': stage == key,
            }
            for key in ('uncurated', 'in_curation', 'published',
                        'approved_public', 'archived')
            if key != 'archived' or can_see_archived
        ]
        section_links = [{'key': 'all', 'label': 'All sections'}]
        section_links += [{'key': str(gw['group'].pk), 'label': gw['group'].name}
                          for gw in groups_with_items]
        if ungrouped_visible:
            section_links.append({'key': 'ungrouped', 'label': 'Ungrouped Items'})
        for link in section_links:
            link['url'] = _query(section=link['key'], stage=stage)
            link['active'] = (section_filter or 'all') == link['key']

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'is_viewer_only': is_viewer_only,
            'groups_with_items': groups_with_items,
            # Pre-fetched once, reused by every item card's "Move to group" <select>
            # (catalog-manage-item-card.html) — passing `catalog.groups.all` straight
            # through `{% include %}` instead would re-run that query once per card.
            'all_groups': groups,
            'ungrouped_items': ungrouped_items,
            'ungrouped_displayed': ungrouped_displayed,
            'ungrouped_can_curate': ungrouped_can_curate,
            'archived': archived_shown,
            'can_see_archived': can_see_archived,
            'overview': overview,
            'total_items': total_items,
            'archived_total': len(archived),
            'stage_tiles': stage_tiles,
            'master_changed_url': _query(stage='master_changed', section=section_filter),
            'status_filter': stage,
            'status_filter_label': OVERVIEW_LABELS.get(stage),
            'clear_stage_url': _query(section=section_filter),
            'section_filter': section_filter,
            'section_links': section_links,
            'removable_items': card_items if is_admin else [],
            'record_info': build_catalog_record_info(catalog),
        }
        if is_admin:
            ctx['add_picker_masters'] = _add_picker_masters(user, catalog, lookups)
            ctx['choose_recipients'] = recipient_mode(user) == CHOOSE
        if is_admin or ungrouped_can_curate:
            ungrouped_scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
            ctx['ungrouped_access'] = collaborators_context(
                request, ungrouped_scope or CatalogUngroupedScope(catalog=catalog),
                add_url_name='catalog_ungrouped_access_group_add',
                revoke_url_name='catalog_ungrouped_access_group_revoke',
                create_url_name='catalog_ungrouped_access_group_create',
                member_add_url_name='catalog_ungrouped_access_group_member_add',
                member_remove_url_name='catalog_ungrouped_access_group_member_remove',
                member_role_update_url_name='catalog_ungrouped_access_group_member_role_update',
                invite_create_url_name='catalog_ungrouped_access_group_invite_create',
                invite_send_url_name='catalog_ungrouped_access_group_invite_send',
                invite_revoke_url_name='catalog_ungrouped_access_group_invite_revoke',
                invite_update_url_name='catalog_ungrouped_access_group_invite_update',
                url_pk_override=catalog.pk,
            )
            ctx['ungrouped_access']['is_admin'] = is_admin
            ctx['ungrouped_access'].update(section_notify_context(catalog))

        ctx.update(collaborators_context(
            request, catalog,
            add_url_name='catalog_access_group_add',
            revoke_url_name='catalog_access_group_revoke',
            create_url_name='catalog_access_group_create',
            member_add_url_name='catalog_access_group_member_add',
            member_remove_url_name='catalog_access_group_member_remove',
            member_role_update_url_name='catalog_access_group_member_role_update',
            invite_create_url_name='catalog_access_group_invite_create',
            invite_send_url_name='catalog_access_group_invite_send',
            invite_revoke_url_name='catalog_access_group_invite_revoke',
            invite_update_url_name='catalog_access_group_invite_update',
        ))
        ctx.update(_catalog_comments_context(catalog, request.user))
        return render(request, 'catalog-detail.html', ctx)
