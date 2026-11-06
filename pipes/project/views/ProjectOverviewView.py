from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.config.models import ConfigRecord
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream
from pipes.family.models import FamilyKind


class ProjectOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        ctx = {'entity': entity}
        ctx.update(collaborators_context(request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['kind'] = entity.kind
        ctx['family'] = entity.family
        ctx['list_url'] = reverse('project_list')
        # Collect all entity PKs in the subgraph (project + all descendants)
        subgraph_pks = {entity.pk} | {d.pk for d in downstream(entity)}

        ctx['source_configs'] = ConfigRecord.objects.filter(
            anchor__pk__in=subgraph_pks
        ).order_by('-created_at')
        ctx['source_diagrams'] = DiagramRecord.objects.filter(
            anchor__pk__in=subgraph_pks
        ).order_by('-created_at')

        ctx['is_editor'] = request.user.is_superuser or user_has_role_on_object(request.user, entity, min_level=3)

        # Descendants by kind — for delete confirmation modal (admins only)
        if ctx.get('is_admin'):
            family_kinds = {
                (fk.family_id, fk.kind): fk.label_plural
                for fk in FamilyKind.objects.filter(family=entity.family)
            }
            descendants_by_kind = {}
            for d in downstream(entity).prefetch_related(
                Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
            ):
                label = family_kinds.get((d.family, d.kind), d.kind)
                meta = d.current_versions[0].metadata if d.current_versions else {}
                descendants_by_kind.setdefault(label, []).append({
                    'name': d.name,
                    'family': d.family,
                    'description': (meta.get('description') or '')[:60],
                })
            ctx['descendants_by_kind'] = descendants_by_kind

        return render(request, 'project-overview.html', ctx)
