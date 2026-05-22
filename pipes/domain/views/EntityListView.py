from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity


class EntityListView(LoginRequiredMixin, ListView):
    model = Entity
    template_name = 'entity-list.html'
    context_object_name = 'entities'
    paginate_by = 50

    def get_queryset(self):
        family = self.kwargs['family']
        kind = self.kwargs['kind']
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
        ctx['family'] = self.kwargs['family']
        ctx['kind'] = self.kwargs['kind']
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
            groups = groups_by_entity.get(entity.pk, [])
            if groups:
                group_pks = [g.pk for g in groups]
                entity.collaborator_count = (
                    GroupMembership.objects
                    .filter(group__pk__in=group_pks)
                    .values('user')
                    .distinct()
                    .count()
                )
            else:
                entity.collaborator_count = 0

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
