from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.notification.helpers.curation.recipients import resolve_curator_notifications, section_qualifying_count
from pipes.notification.helpers.curation.reminder import build_reminder_plans
from pipes.notification.helpers.plan import recipient_mode, safe_build


class CatalogGroupNotifyCuratorsPreviewView(LoginRequiredMixin, View):
    """Admin-only preview of the per-CatalogGroup "Send curation reminder email" action on the
    catalog Manage page (ADR 0024 §6, ADR 0044): the reminder as each curator would get it, with
    a box per curator, or a plain sentence when there is nobody to email. Sends nothing."""

    def post(self, request, pk, cgid, *args, **kwargs):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid, catalog_id=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog_group.catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied
        return reminder_preview(request, catalog_group.catalog, catalog_group, catalog_group.name)


def reminder_preview(request, catalog, scope, section_name):
    """The step-2 fragment for one section (shared by the group and ungrouped previews)."""
    notifications = resolve_curator_notifications(catalog, scope=scope) if scope is not None and scope.pk else []
    plans = safe_build(build_reminder_plans, request, catalog, notifications) or []
    if plans:
        by_key = {f'curator:{(n.user.email or "").strip().lower()}': n for n in notifications}
        rows = []
        for plan in plans:
            notification = by_key[plan.key]
            rows.append({
                'plan': plan, 'group': plan.to[0], 'count': len(notification.items),
                'email': plan.to[0].addresses[0],
                'name': notification.user.get_full_name() or notification.user.get_username(),
            })
        return HttpResponse(render_to_string('notification/curation/_reminder_preview.html', {
            'rows': rows, 'section_name': section_name,
            'total_items': len({ni.item.pk for n in notifications for ni in n.items}), 'environment': settings.PIPES_ENVIRONMENT,
            'mode': recipient_mode(request.user), 'form_id': 'notify-curators-form'}, request=request))
    waiting = section_qualifying_count(catalog, scope) if scope is not None else 0
    if waiting:
        noun = 'item' if waiting == 1 else 'items'
        verb = 'needs' if waiting == 1 else 'need'
        message = (f'{waiting} {noun} in "{section_name}" {verb} curation, but no member of this section\'s access '
                   f'groups has the Curator role, so there is no one to email. Give someone the Curator role '
                   f'under this section\'s access, then send the reminder.')
    else:
        message = f'Nothing in "{section_name}" needs curation right now, so there is no one to remind.'
    from django.utils.html import format_html
    return HttpResponse(format_html('<p class="mb-0" data-ep-empty>{}</p>', message))
