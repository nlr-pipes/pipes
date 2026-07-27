from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity


def _normalize_date(value):
    """Truncate ISO datetime to yyyy-mm-dd string."""
    if isinstance(value, str) and len(value) >= 10:
        return value[:10]
    return value or ''


class ProjectMilestoneListView(LoginRequiredMixin, TemplateView):
    template_name = 'project-milestone-list.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        family = self.request.session.get('active_family', 'default')
        entities = self._accessible_entities(family)
        milestones = []
        for entity in entities:
            v = entity.current_version
            if not v:
                continue
            entity_name = v.metadata.get('name', entity.name)
            for m in v.metadata.get('milestones', []):
                milestones.append({
                    'entity_pk': entity.pk,
                    'entity_name': entity_name,
                    'name': m.get('name', ''),
                    'description': m.get('description', ''),
                    'date': _normalize_date(m.get('date', '')),
                })

        q = self.request.GET.get('q', '').strip()
        if q:
            q_lower = q.lower()
            milestones = [
                m for m in milestones
                if q_lower in m['name'].lower()
                or q_lower in m['entity_name'].lower()
                or q_lower in m['description'].lower()
            ]

        milestones.sort(key=lambda x: (x['date'], x['entity_name']))
        today = date.today().isoformat()
        ctx['upcoming'] = [m for m in milestones if m['date'] >= today]
        ctx['completed'] = sorted(
            (m for m in milestones if m['date'] < today),
            key=lambda x: (x['date'], x['entity_name']),
            reverse=True,
        )
        ctx['q'] = q
        ctx['has_milestones'] = bool(milestones) or bool(q)
        ctx['family'] = family
        ctx['kind'] = 'project'
        ctx['entity'] = None
        return ctx

    def _accessible_entities(self, family):
        user = self.request.user
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind='project')
        ct = ContentType.objects.get_for_model(Entity)
        urb_ids = UserResourceBinding.objects.filter(
            content_type=ct, user=user,
        ).values_list('object_id', flat=True)
        user_groups = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            content_type=ct, group__in=user_groups,
        ).values_list('object_id', flat=True)
        combined_ids = set(urb_ids) | set(grb_ids)
        return Entity.objects.filter(pk__in=combined_ids, family=family, kind='project')
