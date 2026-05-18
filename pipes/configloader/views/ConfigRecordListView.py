from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.intake.models import IntakeRecord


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
        ct_config = ContentType.objects.get_for_model(ConfigRecord)

        # Get all content type IDs the user has bindings on
        user_ct_ids = UserResourceBinding.objects.filter(
            user=user,
        ).values_list('content_type_id', flat=True).distinct()

        if not user_ct_ids.exists():
            return []

        # For each content type, find matching object IDs the user can access,
        # then find IntakeRecords where target matches.
        # One query per distinct content type (typically just a handful) rather
        # than one OR clause per binding row.
        result_ids = []
        for ct_id in user_ct_ids:
            obj_ids = UserResourceBinding.objects.filter(
                user=user,
                content_type_id=ct_id,
            ).values_list('object_id', flat=True)

            matching = IntakeRecord.objects.filter(
                source_content_type=ct_config,
                target_content_type_id=ct_id,
                target_object_id__in=obj_ids,
            ).values_list('source_object_id', flat=True)

            result_ids.extend(list(matching))

        return result_ids
