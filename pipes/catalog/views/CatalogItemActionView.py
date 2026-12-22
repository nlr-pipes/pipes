from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import STALE_MESSAGE, TransitionError
from pipes.catalog.helpers.logo import (
    master_logo_url, prepare_logo, prepare_logo_if_changed, prepare_master_logo, trimmed_logo_url,
)
from pipes.catalog.helpers.metadata_submission import (
    MetadataFormError, apply_and_validate_metadata,
)
from pipes.notification.helpers.approval.public_approval import build_public_approval_plan, preview_context
from pipes.notification.helpers.plan import parse_selection, recipient_mode, safe_build, send_plans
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
PENDING_EDIT_ACTIONS = {'save', 'reload_logo'}

# Non-form actions refused when the pending content changed since the page was opened.
CONTENT_CHECKED_ACTIONS = {'start', 'discard', 'reload_logo'}

SUCCESS_MESSAGES = {
    'save': 'Your changes were saved.',
    'start': 'Moved to In Curation.',
    'return': 'Moved back to Uncurated.',
    'curate': 'Marked Published.',
    'withdraw': 'Curation withdrawn.',
    'approve_public': 'The item was approved for public.',
    'clear_public': 'Approved Public was cleared.',
    'pull_in': "Pulled in the master's latest version.",
    'discard': 'Pending changes were discarded.',
    'set_version_name': 'The version name was saved.',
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
        if request.POST.get('preview') == '1':
            return self._preview(request, item, action)
        was_public = item.approved_public
        try:
            # Downloads and upload checks run here, before _apply takes the row lock,
            # so no remote URL is ever downloaded while the row is locked (ADR 0040 §4).
            logo = self._prefetch_logo(request, item, action)
            result, logo = self._apply(request, item, action, logo)
        except _FormError as exc:
            return self._rerender(request, item, exc.message, exc.attempted)
        except TransitionError as exc:
            return self._rerender(request, item, exc.message)

        emailed_note = ''
        if action == 'approve_public' or (action == 'curate' and result.approved_public):
            # The item's contacts hear about it only when it newly becomes public (ADR 0043);
            # who is emailed is the plan filtered by the mode and the ticked boxes (ADR 0044).
            plan = safe_build(
                build_public_approval_plan, request, result,
                notify_contacts=result.approved_public and not was_public)
            emailed = send_plans([plan] if plan else [], parse_selection(request.POST), request.user)
            emailed_note = f' Emailed: {", ".join(emailed)}.' if emailed else ' No email was sent.'
        messages.success(request, SUCCESS_MESSAGES[action] + emailed_note)
        if logo is not None and logo.error:
            messages.warning(request, f'Logo could not be loaded: {logo.error}')
        return redirect(reverse(DETAIL_URL_NAMES[item.entity.kind], kwargs={'pk': item.pk}))

    def _preview(self, request, item, action):
        """Step 2 of Approve for Public Release and Publish Curated Version (ADR 0044).

        200 with the approval email when this submission would end with the item public;
        204 when it would not (no email, or the real action will report the problem), so the
        page then posts the real action directly. Never writes."""
        post = request.POST
        agree = (post.get('agree_publication_disclaimer') == '1'
                 and post.get('verified_org_license') == '1')
        if item.archived:
            return HttpResponse(status=204)
        was_public = item.approved_public
        if action == 'approve_public':
            if item.status != CatalogItemStatus.PUBLISHED or item.approved_public or not agree:
                return HttpResponse(status=204)
            item.approved_public = True
        elif action == 'curate':
            if not _pending_editable(item):
                return HttpResponse(status=204)
            try:
                new_metadata = self._validated_metadata(item, post)
            except _FormError:
                return HttpResponse(status=204)
            item.pending_metadata = new_metadata
            if not lifecycle.will_be_public(
                    item, agree=agree, confirm_changes=post.get('confirm_pending_changes') == '1'):
                return HttpResponse(status=204)
            item.live_metadata = new_metadata
            item.approved_public = True
        else:
            return HttpResponse(status=204)
        plan = safe_build(build_public_approval_plan, request, item, notify_contacts=not was_public)
        if plan is None:
            return HttpResponse(status=204)
        form_id = 'curation-live-form' if action == 'approve_public' else 'curation-form'
        return HttpResponse(render_to_string('notification/approval/_approval_preview.html', {
            **preview_context(plan, item), 'environment': settings.PIPES_ENVIRONMENT,
            'mode': recipient_mode(request.user), 'form_id': form_id}, request=request))

    def _prefetch_logo(self, request, item, action):
        """The LogoResult the action will store, from an unlocked read of the item.
        None when the action stores no logo. `_apply` re-checks it under the lock."""
        if action == 'pull_in':
            return prepare_master_logo(item.entity)
        if not _pending_editable(item):
            return None  # the locked step refuses the action without a download
        if action == 'reload_logo':
            return prepare_logo(trimmed_logo_url(item.pending_metadata))
        if action in FORM_ACTIONS:
            try:
                new_metadata = self._validated_metadata(item, request.POST)
            except _FormError:
                return None  # the locked step reports the form error
            return prepare_logo_if_changed(item.pending_metadata, new_metadata)
        return None

    def _rerender(self, request, item, error, attempted=None):
        item = CatalogItem.objects.select_related('entity', 'catalog', 'group').get(pk=item.pk)
        ctx = build_item_context(request.user, item, item.entity.kind, form_metadata=attempted)
        ctx['error'] = error
        # The Publish step's version name box keeps what the curator typed.
        ctx['attempted_version_name'] = ' '.join(request.POST.get('version_name', '').split())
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
        # Making an item public needs both the Publication Disclaimers and the verification box.
        agree = (post.get('agree_publication_disclaimer') == '1'
                 and post.get('verified_org_license') == '1')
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
            if action == 'reload_logo' and logo is None:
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
            version_name = post.get('version_name', '')
            if not fresh.version_name and not ' '.join(version_name.split()):
                raise TransitionError('Enter a version name before publishing the curated version.')
            return lifecycle.curate(
                fresh, user, comment, agree_publication_disclaimer=agree,
                confirm_pending_changes=confirm_changes, version_name=version_name, **kw)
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
