from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import UserResourceBinding
from pipes.diagrambuilder.models import DiagramRecord
from pipes.intake.models import IntakeRecord


class DiagramRecordListView(LoginRequiredMixin, ListView):
    model = DiagramRecord
    template_name = 'diagram-list.html'
    context_object_name = 'diagram_records'

    def get_queryset(self):
        user = self.request.user
        ct_diagram = ContentType.objects.get_for_model(DiagramRecord)

        explicit_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_diagram,
        ).values_list('object_id', flat=True)

        inferred_ids = self._inferred_diagram_ids(user)

        return DiagramRecord.objects.filter(
            Q(pk__in=explicit_ids) | Q(pk__in=inferred_ids)
        ).distinct().order_by('-created_at')

    def _inferred_diagram_ids(self, user):
        ct_diagram = ContentType.objects.get_for_model(DiagramRecord)

        user_ct_ids = UserResourceBinding.objects.filter(
            user=user,
        ).values_list('content_type_id', flat=True).distinct()

        if not user_ct_ids.exists():
            return []

        result_ids = []
        for ct_id in user_ct_ids:
            obj_ids = UserResourceBinding.objects.filter(
                user=user,
                content_type_id=ct_id,
            ).values_list('object_id', flat=True)

            matching = IntakeRecord.objects.filter(
                source_content_type=ct_diagram,
                target_content_type_id=ct_id,
                target_object_id__in=obj_ids,
            ).values_list('source_object_id', flat=True)

            result_ids.extend(list(matching))

        return result_ids
