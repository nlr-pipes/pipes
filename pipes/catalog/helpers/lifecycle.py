"""CatalogItem lifecycle service (ADR 0029 §2-§6).

The only module allowed to write curation state on per-catalog CatalogItem rows.
Every mutator runs in a transaction, re-reads the row with a lock, appends one
history line, saves, and returns the fresh instance.
"""
import copy
from functools import wraps

from django.db import IntegrityError, transaction
from django.utils import timezone

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.notify import _curators_for_resource
from pipes.catalog.helpers.visibility import (
    is_catalog_admin, user_can_curate_item, user_can_see_master,
)
from pipes.catalog.models import CatalogItem

S = CatalogItem.Status
STALE_MESSAGE = 'This item changed since you opened it. Reload and try again.'
PUBLIC_CLEARED_ON_CURATE = 'Approved Public cleared (new version released internally)'


class TransitionError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _actor(user):
    if user is None:
        return 'system'
    return ' '.join((user.get_full_name() or user.email).split())


def append_history(item, user_or_none, action, comment=''):
    """Append one history line to item.note. Does not save."""
    comment = ' '.join((comment or '').split())
    line = f'{timezone.localtime(timezone.now()):%Y-%m-%d %H:%M} · {_actor(user_or_none)} · {action}'
    if comment:
        line += f' · "{comment}"'
    item.note = f'{item.note}\n{line}' if item.note else line


ARCHIVED_MESSAGE = 'This item is archived. Restore it first.'


def _locked(func=None, *, allow_archived=False):
    """Run func(item, ...) on a locked, freshly read row; honours expected_status.

    Archived rows are refused unless allow_archived is set (only restore)."""
    if func is None:
        return lambda f: _locked(f, allow_archived=allow_archived)

    @wraps(func)
    def wrapper(item, *args, expected_status=None, **kwargs):
        with transaction.atomic():
            fresh = CatalogItem.objects.select_for_update().get(pk=item.pk)
            if fresh.archived and not allow_archived:
                raise TransitionError(ARCHIVED_MESSAGE)
            if expected_status is not None and fresh.status != expected_status:
                raise TransitionError(STALE_MESSAGE)
            func(fresh, *args, **kwargs)
            fresh.save()
            return fresh
    return wrapper


def _master_metadata(entity):
    version = entity.current_version
    if version is None:
        raise TransitionError('The master has no metadata to copy.')
    return copy.deepcopy(version.metadata)


def _require_status(item, status, hint):
    if item.status != status:
        raise TransitionError(hint)


def _clear_public(item):
    item.approved_public = False
    item.published_by = None
    item.published_at = None


def add_to_catalog(catalog, entity, user):
    if not entity.is_active:
        raise TransitionError('This item was retired by its owner and cannot be added to a catalog.')
    with transaction.atomic():
        if CatalogItem.objects.filter(catalog=catalog, entity=entity).exists():
            raise TransitionError('This item is already in the catalog.')
        metadata = _master_metadata(entity)
        item = CatalogItem(
            catalog=catalog, entity=entity,
            created_by=user, pending_metadata=metadata,
            pending_fingerprint=metadata_fingerprint(metadata),
            status=S.CURATION_REQUIRED,
        )
        append_history(item, user, 'Added to catalog')
        try:
            # Savepoint so a concurrent duplicate add (unique catalog+entity)
            # leaves the outer transaction usable.
            with transaction.atomic():
                item.save()
        except IntegrityError:
            raise TransitionError('This item is already in the catalog.')
        return item


@_locked
def start_curation(item, user, comment=''):
    _require_status(item, S.CURATION_REQUIRED,
                    'Only items marked Curation Required can move to In Curation.')
    item.status = S.IN_CURATION
    item.curation_started_by = user
    item.curation_started_at = timezone.now()
    append_history(item, user, 'Curation Required → In Curation', comment)


@_locked
def return_to_required(item, user, comment=''):
    _require_status(item, S.IN_CURATION,
                    'Only items In Curation can go back to Curation Required.')
    item.status = S.CURATION_REQUIRED
    append_history(item, user, 'In Curation → Curation Required', comment)


@_locked
def curate(item, user, comment='', agree_publication_disclaimer=False):
    if item.status == S.CURATION_REQUIRED:
        raise TransitionError('Move it to In Curation first.')
    _require_status(item, S.IN_CURATION, 'Only items In Curation can be curated.')
    item.live_metadata = item.pending_metadata
    item.live_fingerprint = item.pending_fingerprint
    item.pending_metadata = None
    item.pending_fingerprint = ''
    item.status = S.VERSION_CURATED
    item.curated_by = user
    item.curated_at = timezone.now()
    if item.approved_public and not agree_publication_disclaimer:
        _clear_public(item)
        append_history(item, user, PUBLIC_CLEARED_ON_CURATE)
    append_history(item, user, 'In Curation → Version Curated', comment)


@_locked
def withdraw_curation(item, user, comment=''):
    if not item.has_live:
        raise TransitionError('Only items with a curated version can be withdrawn.')
    was_public = item.approved_public
    _clear_public(item)
    if item.has_pending:
        action = f'Curated version withdrawn (pending stays {S(item.status).label})'
    else:
        item.pending_metadata = item.live_metadata
        item.pending_fingerprint = item.live_fingerprint
        item.status = S.IN_CURATION
        # The item enters In Curation now, so the stepper credits this user.
        item.curation_started_by = user
        item.curation_started_at = timezone.now()
        action = 'Version Curated → In Curation (curation withdrawn)'
    item.live_metadata = None
    item.live_fingerprint = ''
    if was_public:
        append_history(item, user, 'Approved Public cleared (curation withdrawn)')
    append_history(item, user, action, comment)


@_locked
def set_approved_public(item, user, agree_publication_disclaimer):
    if item.approved_public:
        raise TransitionError('This item is already approved for public.')
    if item.status != S.VERSION_CURATED:
        raise TransitionError('Only a Version Curated item can be approved for public.')
    if not agree_publication_disclaimer:
        raise TransitionError('Agree to the Publication Disclaimer to approve this item for public.')
    item.approved_public = True
    item.published_by = user
    item.published_at = timezone.now()
    append_history(item, user, 'Approved Public set')


@_locked
def clear_approved_public(item, user, comment=''):
    if not item.approved_public:
        raise TransitionError('This item is not approved for public.')
    _clear_public(item)
    append_history(item, user, 'Approved Public cleared', comment)


@_locked
def update_pending_metadata(item, metadata, user):
    """Replace the pending copy's content. The fingerprint tracks the master source and is untouched."""
    if not item.has_pending:
        raise TransitionError('There is no pending version to edit.')
    item.pending_metadata = metadata


def master_changed(item, master_fingerprint=None):
    """True when the master's current metadata differs from the copy's source
    and was not dismissed. `master_fingerprint`, when given, is the master's
    precomputed current fingerprint (callers batch-load it for many items);
    otherwise the current version is read once here."""
    entity = item.entity
    if not entity.is_active:
        return False
    master_fp = master_fingerprint
    if master_fp is None:
        version = entity.current_version
        if version is None:
            return False
        master_fp = metadata_fingerprint(version.metadata)
    copy_fp = item.pending_fingerprint if item.has_pending else item.live_fingerprint
    return master_fp != copy_fp and master_fp != item.dismissed_fingerprint


@_locked
def pull_in(item, user):
    entity = item.entity
    if not entity.is_active:
        raise TransitionError('The master was retired, so there is nothing to pull in.')
    replaced = item.has_pending
    metadata = _master_metadata(entity)
    item.pending_metadata = metadata
    item.pending_fingerprint = metadata_fingerprint(metadata)
    item.status = S.CURATION_REQUIRED
    item.dismissed_fingerprint = ''
    append_history(item, user, 'Pulled in master update' + (' (replaced pending)' if replaced else ''))


@_locked
def discard_pending(item, user, comment):
    if not item.has_live:
        raise TransitionError('This item has no curated version to fall back to. Remove it instead.')
    if not item.has_pending:
        raise TransitionError('There are no pending changes to discard.')
    if not (comment or '').strip():
        raise TransitionError('Add a note explaining why the pending changes are discarded.')
    item.dismissed_fingerprint = item.pending_fingerprint
    item.pending_metadata = None
    item.pending_fingerprint = ''
    item.status = S.VERSION_CURATED
    append_history(item, user, 'Discarded pending changes', comment.strip())


@_locked
def archive(item, user):
    if item.archived:
        raise TransitionError('This item is already archived.')
    item.archived = True
    item.archived_by = user
    item.archived_at = timezone.now()
    append_history(item, user, 'Archived')


@_locked(allow_archived=True)
def restore(item, user):
    if not item.archived:
        raise TransitionError('This item is not archived.')
    item.archived = False
    item.archived_by = None
    item.archived_at = None
    append_history(item, user, 'Restored')


# ---- Read-only presentation helpers (ADR 0029 §9) ----

def _step_state(index, current_index, done_through):
    if index <= done_through:
        return 'done'
    if index == current_index:
        return 'current'
    return 'todo'


def stepper_steps(item):
    """Five stepper dicts: key, label, state, actor, at."""
    entity = item.entity
    if item.status == S.VERSION_CURATED and not item.has_pending:
        current, done_through = None, 3
    elif item.status == S.IN_CURATION:
        current, done_through = 2, 1
    else:
        current, done_through = 1, 0
    raw = [
        ('version_initialized', 'Version Initialized', entity.created_by, entity.created_at),
        ('curation_required', 'Curation Required', item.created_by, item.created_at),
        ('in_curation', 'In Curation', item.curation_started_by, item.curation_started_at),
        ('version_curated', 'Version Curated', item.curated_by, item.curated_at),
    ]
    steps = []
    for index, (key, label, actor, at) in enumerate(raw):
        state = _step_state(index, current, done_through)
        shown = state in ('done', 'current')
        steps.append({'key': key, 'label': label, 'state': state,
                      'actor': actor if shown else None, 'at': at if shown else None})
    steps.append({
        'key': 'approved_public', 'label': 'Approved Public',
        'state': 'done' if item.approved_public else 'optional',
        'actor': item.published_by if item.approved_public else None,
        'at': item.published_at if item.approved_public else None,
    })
    return steps


def _name(user):
    return user.get_full_name() or user.email


def _scope_curators(item):
    """(names, scope label) for Curators at the item's scope."""
    from pipes.catalog.models import CatalogUngroupedScope
    seen = {}
    for user in _curators_for_resource(item.catalog):
        seen[user.pk] = user
    if item.group_id is not None:
        scope = item.group.name
        for user in _curators_for_resource(item.group):
            seen[user.pk] = user
    else:
        scope = 'Ungrouped'
        ungrouped = CatalogUngroupedScope.objects.filter(catalog=item.catalog).first()
        if ungrouped is not None:
            for user in _curators_for_resource(ungrouped):
                seen[user.pk] = user
    return sorted(_name(u) for u in seen.values()), scope


def whats_next(item, user):
    """Role-based guidance dict, or None for a plain viewer (ADR 0029 §9)."""
    if user_can_curate_item(user, item):
        if item.status == S.CURATION_REQUIRED:
            message = 'Move this item to In Curation to start your review.'
            requirements = ['Review the pending version before you start.']
        elif item.status == S.IN_CURATION:
            message = 'Review the pending version, then mark it Version Curated.'
            requirements = ['Check the metadata is complete and correct.',
                            'Mark it Version Curated to release it to logged-in viewers.']
        elif item.approved_public:
            message = 'This version is curated and public. No action is needed.'
            requirements = []
        else:
            message = 'This version is curated. You can approve it for public viewing.'
            requirements = ['Agree to the Publication Disclaimer when you approve it.']
        return {'role': 'curator', 'message': message,
                'requirements': requirements, 'waiting_on': []}
    if is_catalog_admin(user, item.catalog):
        names, scope = _scope_curators(item)
        listed = ', '.join(names) if names else 'no Curators assigned yet'
        return {
            'role': 'admin',
            'message': (f'Waiting on Curators: {listed} ({scope}). '
                        'To speed this up, grant a user the Curator role on this catalog or section.'),
            'requirements': [], 'waiting_on': names,
        }
    if user_can_see_master(user, item.entity):
        return {
            'role': 'owner',
            'message': ("With the catalog's Curators. Master edits appear here only "
                        'when a Curator pulls them in.'),
            'requirements': [], 'waiting_on': [],
        }
    return None


def blocked_actions(item, user):
    """Curator actions the current state blocks, each with the reason."""
    if not user_can_curate_item(user, item):
        return []
    blocked = []
    if item.status == S.CURATION_REQUIRED:
        blocked.append({'action': 'curate', 'label': 'Mark Version Curated',
                        'reason': 'Requires In Curation'})
    if item.status != S.VERSION_CURATED:
        blocked.append({'action': 'approve_public', 'label': 'Approve Public',
                        'reason': 'Requires Version Curated'})
    if not item.has_live:
        blocked.append({'action': 'withdraw_curation', 'label': 'Withdraw curation',
                        'reason': 'Requires a curated version'})
    return blocked
