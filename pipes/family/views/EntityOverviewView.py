from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.domain.models import Entity
from pipes.family.models import FamilyKind


def _entity_list_url(family, kind):
    if family == 'default' and kind == 'project':
        return reverse('project_list')
    return reverse('entity_list', kwargs={'family': family, 'kind': kind})


def _nav_items_for_family(family):
    nav_items = []
    for fk in FamilyKind.objects.filter(family=family):
        nav_items.append({
            'family':       family,
            'kind':         fk.kind,
            'label':        fk.label or fk.kind,
            'label_plural': fk.label_plural or fk.label or fk.kind,
            'icon':         fk.icon or '',
            'attrs':        [],
        })
    return nav_items


class EntityOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied
        ctx = {'entity': entity}
        ctx.update(collaborators_context(request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['nav_items'] = _nav_items_for_family(entity.family)
        ctx['kind'] = entity.kind
        ctx['family'] = entity.family
        ctx['list_url'] = _entity_list_url(entity.family, entity.kind)
        ctx['source_configs'] = entity.config_records.order_by('-created_at')
        ctx['source_diagrams'] = entity.diagrams.order_by('-created_at')
        return render(request, 'entity-overview.html', ctx)
