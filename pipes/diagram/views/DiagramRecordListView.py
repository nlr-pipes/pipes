from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import UserResourceBinding
from pipes.diagram.models import DiagramRecord


class DiagramRecordListView(LoginRequiredMixin, ListView):
    model = DiagramRecord
    template_name = 'diagram-list.html'
    context_object_name = 'diagram_records'

    def get_queryset(self):
        user = self.request.user
        family = self.request.session.get('active_family', 'default')
        ct_diagram = ContentType.objects.get_for_model(DiagramRecord)

        explicit_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_diagram,
        ).values_list('object_id', flat=True)

        inferred_ids = self._inferred_diagram_ids(user)

        return DiagramRecord.objects.filter(
            Q(pk__in=explicit_ids) | Q(pk__in=inferred_ids),
            family=family,
        ).distinct().order_by('-created_at')

    def _inferred_diagram_ids(self, user):
        from pipes.domain.models import Entity
        ct_entity = ContentType.objects.get_for_model(Entity)
        accessible_entity_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_entity,
        ).values_list('object_id', flat=True)
        if not accessible_entity_ids:
            return DiagramRecord.objects.none().values_list('pk', flat=True)
        return DiagramRecord.objects.filter(
            entities__pk__in=accessible_entity_ids,
        ).values_list('pk', flat=True).distinct()
