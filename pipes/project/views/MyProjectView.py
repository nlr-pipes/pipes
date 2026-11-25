from datetime import datetime

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone
from django.utils.timezone import make_aware
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.docs.models import SideDoc
from pipes.domain.models import Entity
from pipes.family.helpers.section_family import PROJECT_DEFAULT_FAMILY, apply_section_family


class MyProjectView(LoginRequiredMixin, TemplateView):
    template_name = "myproject.html"
    doc_page_slug = "myproject"

    def get(self, request, *args, **kwargs):
        # Opening My Project makes Default the active family (ADR 0011).
        apply_section_family(request, PROJECT_DEFAULT_FAMILY)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["doc_page"] = SideDoc.objects.live().filter(slug=self.doc_page_slug).first()

        user = self.request.user
        family = self.request.session.get('active_family', 'default')
        entities = self._accessible_entities(user, family)

        context["total_projects"] = entities.count()

        recent_cutoff = timezone.now() - timezone.timedelta(days=7)
        context["recent_updates_count"] = entities.filter(created_at__gte=recent_cutoff).count()
        context["recent_projects"] = entities.order_by('-created_at')[:5]

        context.update(self._milestones_context(entities))
        return context

    def _accessible_entities(self, user, family):
        ct_entity = ContentType.objects.get_for_model(Entity)
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind='project')

        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct_entity,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct_entity,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family=family, kind='project',
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()

    def _milestones_context(self, entities):
        now = timezone.now()
        upcoming = []
        for entity in entities:
            version = entity.current_version
            if not version:
                continue
            metadata = version.metadata
            for ms in metadata.get('milestones', []):
                raw_date = ms.get('date')
                if not raw_date:
                    continue
                if isinstance(raw_date, str):
                    try:
                        ms_date = datetime.fromisoformat(raw_date)
                        if ms_date.tzinfo is None:
                            ms_date = make_aware(ms_date)
                    except (ValueError, TypeError):
                        continue
                else:
                    ms_date = raw_date
                if ms_date >= now:
                    upcoming.append({
                        'name': ms.get('name', ''),
                        'date': ms_date,
                        'project_name': metadata.get('name', ''),
                        'project_pk': entity.pk,
                    })

        upcoming.sort(key=lambda m: m['date'])
        return {
            'upcoming_milestones': upcoming[:5],
            'upcoming_milestones_count': len(upcoming),
        }
