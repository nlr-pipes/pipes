from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.logo import prepare_master_logo
from pipes.catalog.helpers.visibility import is_catalog_admin, user_can_see_master
from pipes.catalog.models import Catalog
from pipes.domain.models import Entity
from pipes.catalog.models import CatalogItem
from pipes.notification.helpers.intake.added_by_admin import build_added_by_admin_plans
from pipes.notification.helpers.plan import parse_selection, recipient_mode, safe_build, send_plans

CATALOG_KINDS = ('catalog_model', 'catalog_dataset')


class CatalogItemAddView(LoginRequiredMixin, View):
    """Catalog Admin adds masters to a catalog (ADR 0029 §3, §7).

    All-or-nothing: a bad id 404s the request and a rejected add rolls back
    the ones before it."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not is_catalog_admin(request.user, catalog):
            raise PermissionDenied

        group = None
        group_id = request.POST.get('group_id', '').strip()
        if group_id:
            if not group_id.isdecimal():
                raise Http404
            group = get_object_or_404(catalog.groups, pk=int(group_id))

        raw = request.POST.getlist('entity_ids')
        if not raw or not all(v.isdecimal() for v in raw):
            raise Http404
        ids = list(dict.fromkeys(int(v) for v in raw))
        entities = {e.pk: e for e in Entity.objects.filter(pk__in=ids, kind__in=CATALOG_KINDS)}
        if len(entities) != len(ids):
            raise Http404
        if not all(user_can_see_master(request.user, e) for e in entities.values()):
            raise Http404

        if request.POST.get('preview') == '1':
            for entity in entities.values():
                try:
                    lifecycle.check_can_add(catalog, entity)
                except TransitionError as exc:
                    return HttpResponse(f'{entity.name}: {exc.message}', status=400)
            return self._preview(request, catalog, group, [entities[pk_] for pk_ in ids])

        # Download every master's logo before the transaction (ADR 0040 §4).
        logos = {pk_: prepare_master_logo(entities[pk_]) for pk_ in ids}
        added = []
        try:
            with transaction.atomic():
                for pk_ in ids:
                    item = lifecycle.add_to_catalog(
                        catalog, entities[pk_], request.user, logo=logos[pk_])
                    if group is not None:
                        item.group = group
                        item.save(update_fields=['group'])
                    added.append(item)
        except TransitionError as exc:
            messages.error(request, exc.message)
        else:
            # After commit, never blocks the add: a builder or send failure is logged (ADR 0043, 0044).
            plans = safe_build(build_added_by_admin_plans, request, catalog, added) or []
            emailed = send_plans(plans, parse_selection(request.POST), request.user)
            count = len(ids)
            messages.success(
                request, f'Added {count} item{"s" if count != 1 else ""} to {catalog.name}.'
                + (f' Emailed: {", ".join(emailed)}.' if emailed else ' No email was sent.'))
            for pk_ in ids:
                if logos[pk_].error:
                    messages.warning(request, f'Logo could not be loaded: {logos[pk_].error}')
        return redirect('catalog_detail', pk=catalog.pk)

    def _preview(self, request, catalog, group, entities):
        """Step 2 of the panel: the digests these items would send. Writes nothing (ADR 0044)."""
        items = [
            CatalogItem(catalog=catalog, entity=e, group=group,
                        pending_metadata=e.current_version.metadata if e.current_version else {})
            for e in entities]
        plans = safe_build(build_added_by_admin_plans, request, catalog, items) or []
        if not plans:
            html = ('<p class="text-muted">These items have no contacts. They will be added without email.</p>')
        else:
            html = render_to_string('notification/preview/_preview.html', {
                'plans': plans, 'environment': settings.PIPES_ENVIRONMENT,
                'mode': recipient_mode(request.user), 'switcher': True}, request=request)
        return HttpResponse(html)
