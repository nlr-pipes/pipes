from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.configs.models import ConfigRecord


class ConfigRecordListView(LoginRequiredMixin, ListView):
    model = ConfigRecord
    template_name = 'config-record-list.html'
    context_object_name = 'config_records'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True

        records = ctx['config_records']
        record_pks = [r.pk for r in records]
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        bindings = GroupResourceBinding.objects.filter(
            content_type=ct_config,
            object_id__in=record_pks,
        ).select_related('group')
        groups_by_record = {}
        for b in bindings:
            groups_by_record.setdefault(b.object_id, []).append(b.group)
        for record in records:
            record.collaborator_groups = groups_by_record.get(record.pk, [])

        return ctx

    def get_queryset(self):
        user = self.request.user
        ct_config = ContentType.objects.get_for_model(ConfigRecord)

        explicit_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_config,
        ).values_list('object_id', flat=True)

        inferred_ids = self._inferred_config_ids(user)

        return ConfigRecord.objects.filter(
            Q(pk__in=explicit_ids) | Q(pk__in=inferred_ids)
        ).distinct().order_by('-created_at')

    def _inferred_config_ids(self, user):
        from pipes.domain.models import Entity
        ct_entity = ContentType.objects.get_for_model(Entity)
        accessible_entity_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_entity,
        ).values_list('object_id', flat=True)
        if not accessible_entity_ids:
            return ConfigRecord.objects.none().values_list('pk', flat=True)
        return ConfigRecord.objects.filter(
            entities__pk__in=accessible_entity_ids,
        ).values_list('pk', flat=True).distinct()
