from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.intake.models import IntakeRecord


class ConfigRecordListView(LoginRequiredMixin, ListView):
    model = ConfigRecord
    template_name = 'config-list.html'
    context_object_name = 'config_records'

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
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        accessible_targets = list(
            UserResourceBinding.objects.filter(user=user).values_list('content_type_id', 'object_id')
        )

        if not accessible_targets:
            return []

        conditions = Q()
        for ct_id, obj_id in accessible_targets:
            conditions |= Q(target_content_type_id=ct_id, target_object_id=obj_id)

        return IntakeRecord.objects.filter(
            conditions,
            source_content_type=ct_config,
        ).values_list('source_object_id', flat=True)
