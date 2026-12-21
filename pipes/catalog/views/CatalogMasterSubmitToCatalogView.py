from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.http import HttpResponse
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.logo import prepare_master_logo
from pipes.catalog.helpers.utils import get_submittable_catalogs
from pipes.catalog.helpers.visibility import user_can_edit_master
from pipes.domain.models import Entity
from pipes.catalog.models import CatalogItem
from pipes.notification.helpers.intake.curation_requested import build_curation_requested_plan
from pipes.notification.helpers.intake.submitted import build_submitted_plan
from pipes.notification.helpers.plan import controlled, parse_selection, safe_build, send_plans

MASTER_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master',
    'catalog_dataset': 'mycatalog_dataset_master',
}


class CatalogMasterSubmitToCatalogView(LoginRequiredMixin, View):
    """An Editor+ owner publishes their own master into any catalog they hold
    a role on — self-service, distinct
    from the catalog-Admin-only CatalogItemAddView (ADR 0039)."""

    http_method_names = ['post', 'options']

    def post(self, request, entity_pk, kind, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        if not user_can_edit_master(request.user, entity):
            raise PermissionDenied
        catalog_id = request.POST.get('catalog_id', '')
        if not catalog_id.isdecimal():
            raise Http404
        catalog = get_object_or_404(get_submittable_catalogs(request.user), pk=catalog_id)
        # Pre-approval only exists for a public catalog; a private one ignores it.
        pre_approve_public = catalog.is_public and request.POST.get('pre_approve_public') == '1'
        is_preview = request.POST.get('preview') == '1'
        if pre_approve_public and not (request.POST.get('agree_publication_disclaimer') == '1'
                                       and request.POST.get('verified_org_license') == '1'):
            if is_preview:
                return HttpResponse(
                    'Tick the verification box and the Publication Disclaimers agreement to pre-approve for public release.',
                    status=400)
            # Pre-approval is the submitter's agreement to the Publication Disclaimers (ADR 0023, 0039).
            messages.error(
                request, 'Tick the verification box and the Publication Disclaimers agreement to pre-approve for public release.')
            return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))

        group = None
        group_id = request.POST.get('group_id', '').strip()
        if group_id:
            if not group_id.isdecimal():
                raise Http404
            group = get_object_or_404(catalog.groups, pk=group_id)

        if is_preview:
            try:
                lifecycle.check_can_add(catalog, entity)
            except TransitionError as exc:
                return HttpResponse(exc.message, status=400)
            return self._preview(request, entity, catalog, group, pre_approve_public)

        logo = prepare_master_logo(entity)  # downloaded before any transaction (ADR 0040 §4)
        try:
            item = lifecycle.add_to_catalog(
                catalog, entity, request.user, pre_approve_public=pre_approve_public, group=group,
                logo=logo)
        except TransitionError as exc:
            messages.error(request, exc.message)
            return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))

        # Never blocks the submission: a builder or send failure is logged (ADR 0043, ADR 0044).
        plans = [p for p in (safe_build(build_submitted_plan, request, item),
                             safe_build(build_curation_requested_plan, request, item)) if p]
        emailed = send_plans(plans, parse_selection(request.POST))

        messages.success(
            request,
            f'Published to {catalog.name}.'
            + (' Pre-approved for public once curated.' if pre_approve_public else '')
            + (f' Emailed: {", ".join(emailed)}.' if emailed else ' No email was sent.'))
        if logo.error:
            messages.warning(request, f'Logo could not be loaded: {logo.error}')
        return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))

    def _preview(self, request, entity, catalog, group, pre_approve_public):
        """Step 2 of the modal: the emails this submission would send. Writes nothing (ADR 0044)."""
        version = entity.current_version
        if version is None:
            raise Http404
        item = CatalogItem(
            catalog=catalog, entity=entity, group=group, created_by=request.user,
            pending_metadata=version.metadata, pre_approved_public=pre_approve_public)
        plans = [p for p in (safe_build(build_submitted_plan, request, item),
                             safe_build(build_curation_requested_plan, request, item)) if p]
        html = render_to_string('notification/preview/_preview.html', {
            'plans': plans, 'environment': settings.PIPES_ENVIRONMENT, 'controlled': controlled()}, request=request)
        return HttpResponse(html)
