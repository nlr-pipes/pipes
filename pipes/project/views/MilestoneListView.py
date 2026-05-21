from datetime import datetime

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone
from django.utils.timezone import make_aware
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.project.models import Project


class MilestoneListView(LoginRequiredMixin, TemplateView):
    template_name = 'milestone-list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        projects = self._accessible_projects(self.request.user)
        now = timezone.now()
        upcoming, completed = [], []

        for project in projects:
            for ms in project.metadata.get('milestones', []):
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

                entry = {
                    'name': ms.get('name', ''),
                    'description': ms.get('description', ''),
                    'date': ms_date,
                    'project_name': project.metadata.get('name', ''),
                    'project_pk': project.pk,
                }
                if ms_date >= now:
                    upcoming.append(entry)
                else:
                    completed.append(entry)

        upcoming.sort(key=lambda m: m['date'])
        completed.sort(key=lambda m: m['date'], reverse=True)

        context['upcoming_milestones'] = upcoming
        context['completed_milestones'] = completed
        return context

    def _accessible_projects(self, user):
        ct_project = ContentType.objects.get_for_model(Project)
        if user.is_superuser:
            return Project.objects.all()

        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct_project,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct_project,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Project.objects.filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
