from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity


class ProjectListView(LoginRequiredMixin, ListView):
    model = Entity
    template_name = 'project/project-list.html'
    context_object_name = 'entities'
    paginate_by = 50

    def get_queryset(self):
        family = self.request.session.get('active_family', 'default')
        kind = 'project'
        qs = self._accessible_entities(self.request.user, family, kind)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(versions__metadata__name__icontains=q)
                | Q(versions__metadata__title__icontains=q)
                | Q(versions__metadata__owner__first_name__icontains=q)
                | Q(versions__metadata__owner__last_name__icontains=q)
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['family'] = self.request.session.get('active_family', 'default')
        ctx['kind'] = 'project'
        ctx['q'] = self.request.GET.get('q', '')

        entities = ctx['entities']
        ct = ContentType.objects.get_for_model(Entity)
        entity_pks = [e.pk for e in entities]

        bindings = GroupResourceBinding.objects.filter(
            content_type=ct,
            object_id__in=entity_pks,
        ).select_related('group')

        groups_by_entity = {}
        for b in bindings:
            groups_by_entity.setdefault(b.object_id, []).append(b.group)

        for entity in entities:
            entity.access_groups = groups_by_entity.get(entity.pk, [])

        config_qs = ConfigRecord.objects.filter(
            entities__pk__in=entity_pks,
        ).order_by('-created_at')
        config_by_entity = {}
        for cfg in config_qs:
            for eid in cfg.entities.filter(pk__in=entity_pks).values_list('pk', flat=True):
                if eid not in config_by_entity:
                    config_by_entity[eid] = cfg

        for entity in entities:
            entity.latest_config = config_by_entity.get(entity.pk)

        return ctx

    def _accessible_entities(self, user, family, kind):
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind=kind)

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family=family, kind=kind,
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
