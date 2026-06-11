from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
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
        ctx['source_configs'] = entity.config_records.order_by('-created_at')
        ctx['source_diagrams'] = entity.diagrams.order_by('-created_at')

        # Project runs via 'runs' relationship — prefetch current versions without N+1
        run_entities = Entity.objects.filter(
            incoming_relationships__source=entity,
            incoming_relationships__label='runs',
        ).prefetch_related(
            Prefetch(
                'versions',
                queryset=EntityVersion.objects.filter(is_current=True),
                to_attr='current_versions',
            )
        ).order_by('name')

        # Model counts per run — one bulk query
        model_count_map = {
            row['source_id']: row['n']
            for row in EntityRelationship.objects
            .filter(source__in=run_entities, label='requires')
            .values('source_id')
            .annotate(n=Count('id'))
        }

        ctx['project_runs'] = [
            {
                'entity': run,
                'meta': run.current_versions[0].metadata if run.current_versions else {},
                'model_count': model_count_map.get(run.pk, 0),
            }
            for run in run_entities
        ]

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

        return render(request, 'project/project-overview.html', ctx)
