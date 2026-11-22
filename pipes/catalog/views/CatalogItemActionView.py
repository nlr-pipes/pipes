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
from pipes.catalog.helpers.public_approval_email import send_public_approval_email
from pipes.catalog.helpers.visibility import user_can_curate_item
from pipes.catalog.models import CatalogItem
from pipes.catalog.views.CatalogItemDetailView import build_item_context
from pipes.family.common.validators import BaseValidator
from pipes.family.helpers.metadata_form import (
    apply_metadata_form_submission, validate_required_non_empty_fields,
)
from pipes.family.utils import get_catalog_schema_class

DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}

# Actions that apply the submitted metadata form to the pending copy first.
FORM_ACTIONS = {'save', 'start', 'return', 'curate'}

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
}


class _FormError(Exception):
    """A rejected submission; carries the attempted metadata for re-rendering."""

    def __init__(self, message, attempted=None):
        super().__init__(message)
        self.message = message
        self.attempted = attempted


class CatalogItemActionView(LoginRequiredMixin, View):
    """The single POST endpoint for curating a per-catalog CatalogItem (ADR 0029 §2-§4).

    Edits the pending copy and moves the item through its curation statuses.
    Requires a Curator at the item's scope; Admin alone gets 403 (ADR 0021).
    Every state change goes through `pipes.catalog.helpers.lifecycle`."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, *args, **kwargs):
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity', 'catalog', 'group'),
            pk=pk, catalog__isnull=False)
        if not user_can_curate_item(request.user, item):
            raise PermissionDenied

        action = request.POST.get('action', '')
        try:
            result = self._apply(request, item, action)
        except _FormError as exc:
            return self._rerender(request, item, exc.message, exc.attempted)
        except TransitionError as exc:
            return self._rerender(request, item, exc.message)

        if action == 'approve_public' or (action == 'curate' and result.approved_public):
            send_public_approval_email(request, result)
        messages.success(request, SUCCESS_MESSAGES[action])
        return redirect(reverse(DETAIL_URL_NAMES[item.entity.kind], kwargs={'pk': item.pk}))

    def _rerender(self, request, item, error, attempted=None):
        item = CatalogItem.objects.select_related('entity', 'catalog', 'group').get(pk=item.pk)
        ctx = build_item_context(request.user, item, item.entity.kind, form_metadata=attempted)
        ctx['error'] = error
        return render(request, 'catalog-item-detail.html', ctx)

    def _apply(self, request, item, action):
        post = request.POST
        if action not in SUCCESS_MESSAGES:
            raise TransitionError('Unknown action. Reload the page and try again.')
        expected_status = post.get('expected_status', '')
        if not expected_status:
            raise TransitionError(STALE_MESSAGE)
        comment = post.get('comment', '')
        agree = post.get('agree_publication_disclaimer') == '1'
        user = request.user
        kw = {'expected_status': expected_status}

        with transaction.atomic():
            fresh = CatalogItem.objects.select_for_update().select_related('entity').get(pk=item.pk)
            if fresh.status != expected_status:
                raise TransitionError(STALE_MESSAGE)
            if fresh.has_pending and post.get('pending_fingerprint', '') != fresh.pending_fingerprint:
                raise TransitionError(STALE_MESSAGE)
            if (fresh.has_pending and (action in FORM_ACTIONS or action == 'discard')
                    and post.get('pending_content_fingerprint', '')
                    != metadata_fingerprint(fresh.pending_metadata)):
                raise TransitionError(STALE_MESSAGE)

            if action in FORM_ACTIONS and fresh.has_pending and not fresh.archived:
                new_metadata = self._validated_metadata(fresh, post)
                lifecycle.update_pending_metadata(fresh, new_metadata, user, **kw)

            if action == 'save':
                if not fresh.has_pending:
                    raise TransitionError('There is no pending version to edit.')
                return CatalogItem.objects.get(pk=item.pk)
            if action == 'start':
                return lifecycle.start_curation(fresh, user, comment, **kw)
            if action == 'return':
                return lifecycle.return_to_required(fresh, user, comment, **kw)
            if action == 'curate':
                return lifecycle.curate(
                    fresh, user, comment, agree_publication_disclaimer=agree, **kw)
            if action == 'withdraw':
                return lifecycle.withdraw_curation(fresh, user, comment, **kw)
            if action == 'approve_public':
                return lifecycle.set_approved_public(fresh, user, agree, **kw)
            if action == 'clear_public':
                return lifecycle.clear_approved_public(fresh, user, comment, **kw)
            if action == 'pull_in':
                return lifecycle.pull_in(fresh, user, **kw)
            return lifecycle.discard_pending(fresh, user, comment, **kw)

    def _validated_metadata(self, item, post):
        entity = item.entity
        schema_class = get_catalog_schema_class(entity.family, entity.kind)
        if schema_class is None:
            raise _FormError(
                f"No schema is registered for family '{entity.family}'. "
                'Metadata cannot be edited until the family is synced '
                '(run the sync_families management command).')
        new_metadata = apply_metadata_form_submission(item.pending_metadata, schema_class, post)
        validator_class = type(
            '_CatalogItemActionValidator', (BaseValidator,), {'SCHEMA_CLASS': schema_class})
        validator = validator_class(new_metadata)
        non_empty_errors = validate_required_non_empty_fields(new_metadata, schema_class)
        if not validator.validate() or non_empty_errors:
            raise _FormError('; '.join(validator.errors + non_empty_errors), new_metadata)
        return new_metadata
