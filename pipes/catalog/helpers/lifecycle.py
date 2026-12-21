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
from pipes.catalog.helpers.logo import LogoResult
from pipes.common.helpers.storage import delete_stored
from pipes.catalog.helpers.visibility import (
    is_catalog_admin, user_can_curate_item, user_can_see_master,
)
from pipes.catalog.models import CatalogItem, CatalogItemStatus

S = CatalogItemStatus

START_FIRST_MESSAGE = 'Start curation before you edit the pending version.'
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


def _strip_text_leaves(value):
    """Recursively strip every string leaf (dict values, list items, and the
    value itself). Neutralizes the one-way whitespace normalisation the
    curation form applies to every text/textarea field on submission
    (pipes/family/helpers/metadata_form.py's `_read_field`), so a form
    resubmission with no real edit can never look changed just because
    leading/trailing whitespace was stripped."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [_strip_text_leaves(v) for v in value]
    if isinstance(value, dict):
        return {k: _strip_text_leaves(v) for k, v in value.items()}
    return value


def _delete_unless_kept(item, name):
    """Delete stored file `name` after commit unless either logo slot still holds it."""
    if name and name not in (item.logo.name, item.pending_logo.name):
        delete_stored(name)


def _apply_logo_result(item, user, logo):
    """Set pending_logo from a finished LogoResult (ADR 0040 §4). None changes nothing.

    A file replaces pending_logo, a blank URL clears it, and an error clears the
    now-mismatched file and records the reason. Never downloads anything."""
    if logo is None:
        return
    old = item.pending_logo.name
    if logo.file is not None:
        item.pending_logo.save(logo.file.name or 'logo.png', logo.file, save=False)
    else:
        item.pending_logo = None
        if logo.error:
            append_history(item, user, f'Logo could not be loaded: {logo.error}')
    _delete_unless_kept(item, old)


def _move_logo(item, src, dst):
    """Move the stored file name from field `src` to field `dst` (no copy, no
    re-upload); the file `dst` held before is deleted after commit."""
    displaced = getattr(item, dst).name
    setattr(item, dst, getattr(item, src).name or None)
    setattr(item, src, None)
    _delete_unless_kept(item, displaced)


def _drop_logo(item, field):
    name = getattr(item, field).name
    setattr(item, field, None)
    _delete_unless_kept(item, name)


def pre_approval_unchanged(item):
    """True when item.pre_approved_public is set and the pending copy still
    matches exactly what the submitter agreed to publish, modulo the
    curation form's own whitespace normalisation (both sides are compared
    after _strip_text_leaves, so a byte-identical resubmission through the
    form never looks changed on its own)."""
    if not item.pre_approved_public:
        return False
    return (metadata_fingerprint(_strip_text_leaves(item.pending_metadata))
            == item.pre_approved_fingerprint)


def _pre_approval_outcome(item, agree_publication_disclaimer, confirm_pending_changes):
    """What curating applies of a pre-approval: 'unchanged' (the submitter's own agreement),
    'confirmed' (the curator confirmed the changes and agreed), 'not_applied', or None when
    the item has no pre-approval. The one rule behind `curate` and `will_be_public`."""
    if not item.pre_approved_public:
        return None
    if pre_approval_unchanged(item):
        return 'unchanged'
    if confirm_pending_changes and agree_publication_disclaimer:
        return 'confirmed'
    return 'not_applied'


def will_be_public(item, *, agree, confirm_changes=False):
    """True when curating `item` with these form values leaves it Approved Public (ADR 0044).

    Pure: reads the row, writes nothing. Used by the email preview, which only has a step 2 when
    an approval email would be sent, and kept equal to `curate` by sharing its pre-approval rule."""
    outcome = _pre_approval_outcome(item, agree, confirm_changes)
    if outcome is not None:
        return outcome in ('unchanged', 'confirmed')
    return bool(item.approved_public and agree)


def check_can_add(catalog, entity):
    """Raise TransitionError when `entity` cannot be added to `catalog`: the refusals `add_to_catalog`
    makes, for the email preview to apply before it shows anything (ADR 0044)."""
    if not entity.is_active:
        raise TransitionError('This item was retired by its owner and cannot be added to a catalog.')
    if CatalogItem.objects.filter(catalog=catalog, entity=entity).exists():
        raise TransitionError('This item is already in the catalog.')


def add_to_catalog(catalog, entity, user, pre_approve_public=False, group=None,
                   logo: LogoResult | None = None):
    if not entity.is_active:
        raise TransitionError('This item was retired by its owner and cannot be added to a catalog.')
    with transaction.atomic():
        if CatalogItem.objects.filter(catalog=catalog, entity=entity).exists():
            raise TransitionError('This item is already in the catalog.')
        metadata = _master_metadata(entity)
        item = CatalogItem(
            catalog=catalog, entity=entity, group=group,
            created_by=user, pending_metadata=metadata,
            pending_fingerprint=metadata_fingerprint(metadata),
            status=S.UNCURATED,
        )
        append_history(item, user, 'Added to catalog')
        if pre_approve_public:
            item.pre_approved_public = True
            item.pre_approved_fingerprint = metadata_fingerprint(_strip_text_leaves(metadata))
            item.pre_approved_by = user
            item.pre_approved_at = timezone.now()
            append_history(item, user, 'Pre-approved for public pending curation')
        try:
            # Savepoint so a concurrent duplicate add (unique catalog+entity)
            # leaves the outer transaction usable.
            with transaction.atomic():
                item.save()
        except IntegrityError:
            raise TransitionError('This item is already in the catalog.')
        if logo is not None:
            # Stored only once the row exists, so the duplicate-add path above
            # never writes a file (and the upload path gets the real pk).
            _apply_logo_result(item, user, logo)
            item.save(update_fields=['pending_logo', 'note'])
        return item


@_locked
def start_curation(item, user, comment=''):
    _require_status(item, S.UNCURATED,
                    'Only items marked Uncurated can move to In Curation.')
    item.status = S.IN_CURATION
    item.curation_started_by = user
    item.curation_started_at = timezone.now()
    append_history(item, user, 'Uncurated → In Curation', comment)


@_locked
def return_to_required(item, user, comment=''):
    _require_status(item, S.IN_CURATION,
                    'Only items In Curation can go back to Uncurated.')
    item.status = S.UNCURATED
    append_history(item, user, 'In Curation → Uncurated', comment)


@_locked
def curate(item, user, comment='', agree_publication_disclaimer=False, confirm_pending_changes=False,
           version_name=''):
    """Publish the pending copy. `version_name` names this catalog's version when the item has
    none yet; an existing name is kept."""
    if item.status == S.UNCURATED:
        raise TransitionError('Move it to In Curation first.')
    _require_status(item, S.IN_CURATION, 'Only items In Curation can be curated.')
    outcome = _pre_approval_outcome(item, agree_publication_disclaimer, confirm_pending_changes)
    given_name = ' '.join((version_name or '').split())[:100]
    if given_name and not item.version_name:
        item.version_name = given_name
        append_history(item, user, f'Version name set to "{given_name}"')
    _move_logo(item, 'pending_logo', 'logo')
    item.live_metadata = item.pending_metadata
    item.live_fingerprint = item.pending_fingerprint
    item.pending_metadata = None
    item.pending_fingerprint = ''
    item.status = S.PUBLISHED
    item.curated_by = user
    item.curated_at = timezone.now()
    pre_approval_not_applied = False
    if outcome is not None:
        if outcome == 'unchanged':
            item.approved_public = True
            item.published_by = item.pre_approved_by
            item.published_at = timezone.now()
            append_history(item, user, 'Approved Public set (pre-approved at submission)')
        elif outcome == 'confirmed':
            item.approved_public = True
            item.published_by = user
            item.published_at = timezone.now()
            append_history(item, user, 'Approved Public set (changes confirmed publishable)')
        else:
            pre_approval_not_applied = True
        item.pre_approved_public = False
        item.pre_approved_fingerprint = ''
        item.pre_approved_by = None
        item.pre_approved_at = None
    elif item.approved_public and not agree_publication_disclaimer:
        _clear_public(item)
        append_history(item, user, PUBLIC_CLEARED_ON_CURATE)
    append_history(item, user, 'In Curation → Published', comment)
    if pre_approval_not_applied:
        append_history(item, user, 'Pre-approval not applied: record changed during curation')


@_locked
def withdraw_curation(item, user, comment=''):
    if not item.has_live:
        raise TransitionError('Only items with a curated version can be withdrawn.')
    was_public = item.approved_public
    _clear_public(item)
    if item.has_pending:
        _drop_logo(item, 'logo')
        action = f'Curated version withdrawn (pending stays {S(item.status).label})'
    else:
        _move_logo(item, 'logo', 'pending_logo')
        # The withdrawn version goes back to the start of review: a Curator starts
        # curation again before anyone can edit it.
        item.pending_metadata = item.live_metadata
        item.pending_fingerprint = item.live_fingerprint
        item.status = S.UNCURATED
        item.curation_started_by = None
        item.curation_started_at = None
        action = 'Published → Uncurated (curation withdrawn)'
    item.live_metadata = None
    item.live_fingerprint = ''
    if was_public:
        append_history(item, user, 'Approved Public cleared (curation withdrawn)')
    append_history(item, user, action, comment)


@_locked
def set_approved_public(item, user, agree_publication_disclaimer):
    if item.approved_public:
        raise TransitionError('This item is already approved for public.')
    if item.status != S.PUBLISHED:
        raise TransitionError('Only a Published item can be approved for public.')
    if not agree_publication_disclaimer:
        raise TransitionError('Agree to the Publication Disclaimers and confirm the verification box to approve this item for public.')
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
def set_version_name(item, user, version_name):
    """Name this catalog's version of the item. Blank clears it."""
    version_name = ' '.join((version_name or '').split())[:100]
    if version_name == item.version_name:
        raise TransitionError('The version name is unchanged.')
    item.version_name = version_name
    append_history(item, user, f'Version name set to "{version_name}"' if version_name
                   else 'Version name cleared')


@_locked
def set_group(item, user, group):
    """Move the item into `group` (None for ungrouped), within its own catalog
    (the caller validates that). Touches only `group` — status, metadata and
    approved_public are untouched, so curation and publication state survive
    a move or a re-group exactly as they were (ADR 0029 §7)."""
    if group == item.group:
        raise TransitionError('The item is already in that group.')
    old_label = item.group.name if item.group else 'Ungrouped'
    new_label = group.name if group else 'Ungrouped'
    item.group = group
    append_history(item, user, f'Moved from {old_label} to {new_label}')


def _require_editable_pending(item):
    if not item.has_pending:
        raise TransitionError('There is no pending version to edit.')
    if item.status != S.IN_CURATION:
        raise TransitionError(START_FIRST_MESSAGE)


@_locked
def update_pending_metadata(item, metadata, user, logo: LogoResult | None = None):
    """Replace the pending copy's content. The fingerprint tracks the master source and is untouched.

    `logo` is the finished download of a changed `logo_url` (None: leave pending_logo alone)."""
    _require_editable_pending(item)
    item.pending_metadata = metadata
    _apply_logo_result(item, user, logo)


@_locked
def reload_logo(item, user, logo: LogoResult):
    """Retry the pending copy's logo download (ADR 0040 §4); the view downloads first."""
    _require_editable_pending(item)
    url = (item.pending_metadata or {}).get('logo_url')
    if not (isinstance(url, str) and url.strip()):
        raise TransitionError('The pending version has no logo URL to load.')
    _apply_logo_result(item, user, logo)
    if logo.file is not None:
        append_history(item, user, 'Logo reloaded')


@_locked
def set_logo(item, user, file):
    """Set (`file`) or remove (None) the item's logo directly, at any status (ADR 0040 §5).

    Touches only the image: curation state and metadata are untouched. A pending copy gets
    the same image, so the next curation keeps it unless that version names a different
    `logo_url`. The view validates the file before the row lock."""
    old = (item.logo.name, item.pending_logo.name)
    if file is None:
        if not item.logo and not item.pending_logo:
            raise TransitionError('This item has no logo to remove.')
        item.logo = None
        if item.has_pending:
            item.pending_logo = None
        append_history(item, user, 'Logo removed')
    else:
        item.logo.save(file.name or 'logo.png', file, save=False)
        if item.has_pending:
            item.pending_logo.save(file.name or 'logo.png', file, save=False)
        append_history(item, user, 'Logo set')
    for name in old:
        _delete_unless_kept(item, name)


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
def pull_in(item, user, logo: LogoResult | None = None):
    entity = item.entity
    if not entity.is_active:
        raise TransitionError('The master was retired, so there is nothing to pull in.')
    replaced = item.has_pending
    metadata = _master_metadata(entity)
    item.pending_metadata = metadata
    item.pending_fingerprint = metadata_fingerprint(metadata)
    item.status = S.UNCURATED
    item.dismissed_fingerprint = ''
    append_history(item, user, 'Pulled in master update' + (' (replaced pending)' if replaced else ''))
    _apply_logo_result(item, user, logo)


@_locked
def discard_pending(item, user, comment):
    if not item.has_live:
        raise TransitionError('This item has no curated version to fall back to. Remove it instead.')
    if not item.has_pending:
        raise TransitionError('There are no pending changes to discard.')
    if not (comment or '').strip():
        raise TransitionError('Add a note explaining why the pending changes are discarded.')
    item.dismissed_fingerprint = item.pending_fingerprint
    _drop_logo(item, 'pending_logo')
    item.pending_metadata = None
    item.pending_fingerprint = ''
    item.status = S.PUBLISHED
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
    if item.status == S.PUBLISHED and not item.has_pending:
        current, done_through = None, 3
    elif item.status == S.IN_CURATION:
        current, done_through = 2, 1
    else:
        current, done_through = 1, 0
    raw = [
        ('version_initialized', 'Initialized', entity.created_by, entity.created_at),
        ('uncurated', 'Uncurated', item.created_by, item.created_at),
        ('in_curation', 'In Curation', item.curation_started_by, item.curation_started_at),
        ('published', 'Published', item.curated_by, item.curated_at),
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


def guidance_step_key(item):
    """The stepper step that carries the What's next box: the current step, or
    Approved Public once the version is curated."""
    return 'approved_public' if item.status == S.PUBLISHED else item.status


def whats_next(item, user):
    """Role-based guidance dict, or None for a plain viewer (ADR 0029 §9).

    Keys: `role` (curator/owner), `message` (one-line summary),
    `requirements` (the numbered steps to take), `waiting_on` (Curator names)."""
    curator = user_can_curate_item(user, item)
    if item.archived and (curator or is_catalog_admin(user, item.catalog)):
        return {'role': 'curator',
                'message': 'This item is archived, so curation is paused.',
                'requirements': ['A catalog Admin can restore it with the Restore button at the top of the page.'],
                'waiting_on': []}
    if curator:
        if item.status == S.UNCURATED:
            message = 'Your move: start the review.'
            requirements = [
                'Click Start curation in the In Curation step. This tells other curators you are reviewing it.',
                'Then check and correct the pending version in the form on this page.',
            ]
            if item.pre_approved_public:
                requirements.append(
                    'This submission was pre-approved for public. If it reaches Published '
                    'unchanged, it publishes automatically.'
                    if pre_approval_unchanged(item) else
                    'This submission was pre-approved for public, but the record has changed since '
                    'then. It will need the curator to confirm the changes during curation to stay public.')
        elif item.status == S.IN_CURATION:
            message = 'Your move: finish the review.'
            requirements = [
                'Check every field of the pending version in the form, and fix anything wrong.',
                'Click Save changes in the form to keep your edits without releasing them.',
                'Click Publish Curated Version in the Published step to release this version to logged-in catalog viewers with access permissions.',
            ]
            if item.approved_public:
                requirements.append(
                    'This item is Approved Public. To keep it public, tick the Publication Disclaimers '
                    'box in the form before you mark it curated. Otherwise it goes back to logged-in viewers only.')
            if item.pre_approved_public:
                requirements.append(
                    'This item was pre-approved for public by its submitter. Curating it unchanged will '
                    'also make it public automatically.'
                    if pre_approval_unchanged(item) else
                    'This item was pre-approved for public, but you changed it during curation. Tick both '
                    'boxes in the form to keep it public, or leave them unchecked to curate without publishing.')
        elif item.approved_public:
            message = 'Nothing to do. This version is curated and public.'
            requirements = []
        else:
            message = 'Optional: make this version public.'
            requirements = [
                'Read the Publication Disclaimers and tick the box below to agree to them.',
                'Click Approve for Public Release. When the catalog is public, anyone on the internet can then see this version.',
            ]
        return {'role': 'curator', 'message': message,
                'requirements': requirements, 'waiting_on': []}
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
    if item.status == S.UNCURATED:
        blocked.append({'action': 'curate', 'label': 'Publish Curated Version',
                        'reason': 'Requires In Curation'})
    if item.status != S.PUBLISHED:
        blocked.append({'action': 'approve_public', 'label': 'Approve for Public Release',
                        'reason': 'Requires Published'})
    if not item.has_live:
        blocked.append({'action': 'withdraw_curation', 'label': 'Withdraw curation',
                        'reason': 'Requires a curated version'})
    return blocked
