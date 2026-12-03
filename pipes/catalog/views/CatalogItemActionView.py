from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import STALE_MESSAGE, TransitionError
from pipes.catalog.helpers.logo import (
    MAX_LOGO_BYTES, LogoError, LogoResult, master_logo_url, prepare_logo,
    prepare_logo_if_changed, trimmed_logo_url, validate_logo_bytes,
)
from pipes.catalog.helpers.metadata_submission import (
    MetadataFormError, apply_and_validate_metadata,
)
from pipes.catalog.helpers.public_approval_email import send_public_approval_email
from pipes.catalog.helpers.visibility import user_can_curate_item
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.views.CatalogItemDetailView import build_item_context

DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}

# Actions that apply the submitted metadata form to the pending copy first. The pending
# copy is editable only In Curation, so Start curation never reads form fields.
FORM_ACTIONS = {'save', 'return', 'curate'}

# Actions that edit the pending copy: refused unless it exists and is In Curation.
PENDING_EDIT_ACTIONS = {'save', 'upload_logo', 'reload_logo'}

# Non-form actions refused when the pending content changed since the page was opened.
CONTENT_CHECKED_ACTIONS = {'start', 'discard', 'upload_logo', 'reload_logo'}

SUCCESS_MESSAGES = {
    'save': 'Your changes were saved.',
    'start': 'Moved to In Curation.',
    'return': 'Moved back to Curation Required.',
    'curate': 'Marked Version Curated.',
    'withdraw': 'Curation withdrawn.',
    'approve_public': 'The item was approved for public.',
    'clear_public': 'Approved Public was cleared.',
    'pull_in': "Pulled in the master's latest version.",
    'discard': 'Pending changes were discarded.',
    'set_version_name': 'The version name was saved.',
    'upload_logo': 'The logo was saved.',
    'reload_logo': 'The logo was reloaded.',
}


def _pending_editable(item):
    return item.has_pending and not item.archived and item.status == CatalogItemStatus.IN_CURATION


class _FormError(Exception):
    """A rejected submission; carries the attempted metadata for re-rendering."""

    def __init__(self, message, attempted=None):
        super().__init__(message)
        self.message = message
        self.attempted = attempted


class CatalogItemActionView(LoginRequiredMixin, View):
    """The single POST endpoint for curating a per-catalog CatalogItem (ADR 0029 §2-§4).

    Edits the pending copy and moves the item through its curation statuses.
    Requires Curator or Admin at the item's scope: the catalog, the item's group,
    or the ungrouped section (ADR 0029 §7). Anyone else gets 403.
    Every state change goes through `pipes.catalog.helpers.lifecycle`."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, *args, **kwargs):
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity', 'catalog', 'group'),
            pk=pk)
        if not user_can_curate_item(request.user, item):
            raise PermissionDenied

        action = request.POST.get('action', '')
        try:
            # Downloads and upload checks run here, before _apply takes the row lock,
            # so no remote URL is ever downloaded while the row is locked (ADR 0040 §4).
            logo = self._prefetch_logo(request, item, action)
            result, logo = self._apply(request, item, action, logo)
        except _FormError as exc:
            return self._rerender(request, item, exc.message, exc.attempted)
        except TransitionError as exc:
            return self._rerender(request, item, exc.message)

        if action == 'approve_public' or (action == 'curate' and result.approved_public):
            send_public_approval_email(request, result)
        messages.success(request, SUCCESS_MESSAGES[action])
        if logo is not None and logo.error:
            messages.warning(request, f'Logo could not be loaded: {logo.error}')
        return redirect(reverse(DETAIL_URL_NAMES[item.entity.kind], kwargs={'pk': item.pk}))

    def _prefetch_logo(self, request, item, action):
        """The LogoResult the action will store, from an unlocked read of the item.
        None when the action stores no logo. `_apply` re-checks it under the lock."""
        if action == 'pull_in':
            return prepare_logo(master_logo_url(item.entity))
        if not _pending_editable(item):
            return None  # the locked step refuses the action without a download
        if action == 'reload_logo':
            return prepare_logo(trimmed_logo_url(item.pending_metadata))
        if action == 'upload_logo':
            return LogoResult('', file=self._uploaded_logo(request))
        if action in FORM_ACTIONS:
            try:
                new_metadata = self._validated_metadata(item, request.POST)
            except _FormError:
                return None  # the locked step reports the form error
            return prepare_logo_if_changed(item.pending_metadata, new_metadata)
        return None

    def _uploaded_logo(self, request):
        upload = request.FILES.get('logo_file')
        if upload is None:
            raise TransitionError('Choose an image file to upload.')
        if upload.size > MAX_LOGO_BYTES:
            raise TransitionError('The logo file is larger than 2 MB.')
        try:
            return validate_logo_bytes(upload.read())
        except LogoError as exc:
            raise TransitionError(exc.message)

    @staticmethod
    def _absolute_url_builder(request):
        def build_url(url):
            return url if urlsplit(url).scheme else request.build_absolute_uri(url)
        return build_url

    def _rerender(self, request, item, error, attempted=None):
        item = CatalogItem.objects.select_related('entity', 'catalog', 'group').get(pk=item.pk)
        ctx = build_item_context(request.user, item, item.entity.kind, form_metadata=attempted)
        ctx['error'] = error
        return render(request, 'catalog-item-detail.html', ctx)

    def _apply(self, request, item, action, logo):
        """Run the action under the row lock. Returns (fresh item, the LogoResult
        actually stored or None). `logo` is the prefetched result from `post()`;
        it is used only while it still matches the URL being written."""
        post = request.POST
        if action not in SUCCESS_MESSAGES:
            raise TransitionError('Unknown action. Reload the page and try again.')
        expected_status = post.get('expected_status', '')
        if not expected_status:
            raise TransitionError(STALE_MESSAGE)
        comment = post.get('comment', '')
        agree = post.get('agree_publication_disclaimer') == '1'
        confirm_changes = post.get('confirm_pending_changes') == '1'
        user = request.user
        kw = {'expected_status': expected_status}

        with transaction.atomic():
            fresh = CatalogItem.objects.select_for_update().select_related('entity').get(pk=item.pk)
            if fresh.status != expected_status:
                raise TransitionError(STALE_MESSAGE)
            if fresh.has_pending and post.get('pending_fingerprint', '') != fresh.pending_fingerprint:
                raise TransitionError(STALE_MESSAGE)
            if (fresh.has_pending and (action in FORM_ACTIONS or action in CONTENT_CHECKED_ACTIONS)
                    and post.get('pending_content_fingerprint', '')
                    != metadata_fingerprint(fresh.pending_metadata)):
                raise TransitionError(STALE_MESSAGE)

            if action in PENDING_EDIT_ACTIONS:
                if fresh.archived:
                    raise TransitionError(lifecycle.ARCHIVED_MESSAGE)
                if not fresh.has_pending:
                    raise TransitionError('There is no pending version to edit.')
                if fresh.status != CatalogItemStatus.IN_CURATION:
                    raise TransitionError(lifecycle.START_FIRST_MESSAGE)
            if action in ('reload_logo', 'upload_logo') and logo is None:
                raise TransitionError(STALE_MESSAGE)  # became editable after the unlocked read
            if action == 'reload_logo' and logo.url != trimmed_logo_url(fresh.pending_metadata):
                raise TransitionError(STALE_MESSAGE)
            if action == 'pull_in' and logo.url != master_logo_url(fresh.entity):
                raise TransitionError(STALE_MESSAGE)  # the master changed since the download

            if action in FORM_ACTIONS:
                if _pending_editable(fresh):
                    new_metadata = self._validated_metadata(fresh, post)
                    if logo is not None and logo.url != trimmed_logo_url(new_metadata):
                        logo = None
                    lifecycle.update_pending_metadata(fresh, new_metadata, user, logo=logo, **kw)
                else:
                    logo = None

            if action == 'save':
                return CatalogItem.objects.get(pk=item.pk), logo
            if action == 'upload_logo':
                result = lifecycle.set_pending_logo_upload(
                    fresh, user, logo.file, self._absolute_url_builder(request), **kw)
                return result, None
            if action == 'reload_logo':
                return lifecycle.reload_logo(fresh, user, logo, **kw), logo
            if action == 'pull_in':
                return lifecycle.pull_in(fresh, user, logo=logo, **kw), logo
            return self._transition(fresh, user, action, post, comment, agree,
                                    confirm_changes, kw), logo

    @staticmethod
    def _transition(fresh, user, action, post, comment, agree, confirm_changes, kw):
        if action == 'start':
            return lifecycle.start_curation(fresh, user, comment, **kw)
        if action == 'return':
            return lifecycle.return_to_required(fresh, user, comment, **kw)
        if action == 'curate':
            return lifecycle.curate(
                fresh, user, comment, agree_publication_disclaimer=agree,
                confirm_pending_changes=confirm_changes, **kw)
        if action == 'withdraw':
            return lifecycle.withdraw_curation(fresh, user, comment, **kw)
        if action == 'approve_public':
            return lifecycle.set_approved_public(fresh, user, agree, **kw)
        if action == 'clear_public':
            return lifecycle.clear_approved_public(fresh, user, comment, **kw)
        if action == 'set_version_name':
            return lifecycle.set_version_name(fresh, user, post.get('version_name', ''), **kw)
        return lifecycle.discard_pending(fresh, user, comment, **kw)

    def _validated_metadata(self, item, post):
        entity = item.entity
        try:
            return apply_and_validate_metadata(
                item.pending_metadata, entity.family, entity.kind, post)
        except MetadataFormError as exc:
            raise _FormError(exc.message, exc.attempted)
