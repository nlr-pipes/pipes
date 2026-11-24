from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.item_access import describe_item_access
from pipes.catalog.helpers.lifecycle import (
    blocked_actions, guidance_step_key, master_changed, stepper_steps, whats_next,
)
from pipes.catalog.helpers.metadata_submission import no_schema_message
from pipes.catalog.helpers.visibility import (
    archived_items, can_see_pending, is_catalog_admin, status_visible_items,
    user_can_curate_item, user_can_see_master,
)
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.family.helpers.metadata_display import build_metadata_sections, build_team_contact_sections
from pipes.family.helpers.metadata_form import build_metadata_form_fields
from pipes.family.utils import get_catalog_schema_class, get_kind_label

LIST_URL_NAMES = {
    'catalog_model': 'mycatalog_model_list',
    'catalog_dataset': 'mycatalog_dataset_list',
}


MASTER_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master',
    'catalog_dataset': 'mycatalog_dataset_master',
}


def _master_diff(item, copy_metadata):
    """Top-level fields whose value differs between the master's current
    metadata and the copy under review."""
    version = item.entity.current_version
    master = version.metadata if version is not None else {}
    copy_metadata = copy_metadata or {}
    diff = []
    for field in sorted(set(master) | set(copy_metadata)):
        if master.get(field) != copy_metadata.get(field):
            diff.append({'field': field, 'catalog': copy_metadata.get(field),
                         'master': master.get(field)})
    return diff


def build_item_context(user, item, kind, form_metadata=None):
    """Template context for catalog-item-detail.html. `form_metadata`, when
    given, seeds the curator's pending form instead of the stored pending copy
    (used to re-render a rejected submission with the attempted values)."""
    entity = item.entity
    catalog = item.catalog
    is_public_view = not user.is_authenticated
    see_pending = user.is_authenticated and can_see_pending(user, item)
    can_curate = user.is_authenticated and user_can_curate_item(user, item)
    is_admin = user.is_authenticated and is_catalog_admin(user, catalog)
    schema_class = get_catalog_schema_class(entity.family, kind)

    live = item.live_metadata
    pending = item.pending_metadata if see_pending else None
    shown = live if live is not None else pending
    title_meta = shown or {}

    ctx = {
        'item': item,
        # The shared publication-status partial reads its row as `entry`.
        'entry': item,
        'entity': entity,
        'catalog': catalog,
        'meta': title_meta,
        'live_meta': live or {},
        'pending_meta': pending or {},
        'display_name': title_meta.get('display_name') or title_meta.get('name') or entity.name,
        'kind': kind,
        'list_url_name': LIST_URL_NAMES[kind],
        'is_public_view': is_public_view,
        # Resolved from entity.family, not the session's active family, so an
        # anonymous visitor and a mixed-family catalog both label correctly.
        'kind_label': get_kind_label(entity.family, kind),
        'kind_label_plural': get_kind_label(entity.family, kind, plural=True),
        'live_sections': build_metadata_sections(live, schema_class) if live is not None else None,
        'team_contact_sections': (
            build_team_contact_sections(shown, schema_class) if shown is not None else []),
        'steps': stepper_steps(item),
        'guidance_key': guidance_step_key(item),
        'source_config': (entity.configs.filter(context_kind=kind).order_by('created_at').first()
                          if user.is_authenticated else None),
        'whats_next': whats_next(item, user) if user.is_authenticated else None,
        'access': (describe_item_access(user, item, get_kind_label(entity.family, kind))
                   if user.is_authenticated else None),
        'blocked': blocked_actions(item, user) if user.is_authenticated else [],
        'can_curate': can_curate,
        # History names curators and holds comments (Ruling F1).
        'can_see_history': see_pending,
        # Curator controls are hidden on an archived item (the lifecycle refuses it).
        'can_act': can_curate and not item.archived,
        'is_admin': is_admin,
        'master_retired': not entity.is_active,
        'master_url': (
            reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk})
            if user.is_authenticated and user_can_see_master(user, entity) else None),
    }
    if see_pending:
        ctx['pending_sections'] = (
            build_metadata_sections(pending, schema_class) if pending is not None else None)
        changed = master_changed(item)
        ctx['master_changed'] = changed
        ctx['master_diff'] = (
            _master_diff(item, pending if pending is not None else live) if changed else [])
    if can_curate and not item.archived and schema_class is None:
        # Curators would otherwise get no edit form and no reason why.
        ctx['schema_missing_message'] = no_schema_message(entity.family)
    if (can_curate and not item.archived and pending is not None and schema_class is not None
            and item.status == CatalogItemStatus.IN_CURATION):
        form = build_metadata_form_fields(
            form_metadata if form_metadata is not None else pending, schema_class)
        ctx['identity_fields'] = form['identity']
        ctx['metadata_fields'] = form['fields']
        ctx['has_pending_form'] = bool(form['identity'] or form['fields'])
        ctx['pending_fingerprint'] = item.pending_fingerprint
    if can_curate and item.has_pending:
        # Detects a concurrent edit of the pending copy's content (the source
        # fingerprint above only changes on pull-in).
        ctx['pending_content_fingerprint'] = metadata_fingerprint(item.pending_metadata)
    if is_public_view:
        ctx['left_sidebar_hidden'] = True
        ctx['right_sidebar_hidden'] = True
    return ctx


class CatalogItemDetailView(View):
    """Per-catalog item page (ADR 0029 §9). `pk` is the CatalogItem id.

    Visibility follows ADR 0029 §8: anonymous visitors see only a live,
    Approved Public copy in a public catalog; RBAC-bound viewers see a
    status-only page for an item with no live copy; pending content is shown
    only to viewers who pass `can_see_pending`. An archived item is reachable
    only by users for whom `archived_items` contains it."""

    def get(self, request, pk, kind, *args, **kwargs):
        user = request.user
        item = (status_visible_items(user, kind).filter(pk=pk)
                .select_related('entity', 'catalog', 'group').first())
        if item is None:
            archived = (CatalogItem.objects.filter(
                pk=pk, archived=True, entity__kind=kind)
                .select_related('entity', 'catalog', 'group').first())
            if archived is None or not archived_items(user, archived.catalog).filter(pk=pk).exists():
                raise Http404
            item = archived

        ctx = build_item_context(request.user, item, kind)
        return render(request, 'catalog-item-detail.html', ctx)

