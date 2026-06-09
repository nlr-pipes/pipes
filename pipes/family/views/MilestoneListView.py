from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity
from pipes.family.views.EntityOverviewView import _nav_items_for_family


def _normalize_date(value):
    """Truncate ISO datetime to yyyy-mm-dd string."""
    if isinstance(value, str) and len(value) >= 10:
        return value[:10]
    return value or ''


class MilestoneListView(LoginRequiredMixin, TemplateView):
    template_name = 'milestone-list.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        entities = self._accessible_entities()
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

        milestones.sort(key=lambda x: (x['date'], x['entity_name']))
        today = date.today().isoformat()
        ctx['upcoming'] = [m for m in milestones if m['date'] >= today]
        ctx['completed'] = sorted(
            (m for m in milestones if m['date'] < today),
            key=lambda x: (x['date'], x['entity_name']),
            reverse=True,
        )
        ctx['family'] = 'default'
        ctx['kind'] = 'project'
        ctx['nav_items'] = _nav_items_for_family('default')
        ctx['entity'] = None
        return ctx

    def _accessible_entities(self):
        user = self.request.user
        if user.is_superuser:
            return Entity.objects.filter(family='default', kind='project')
        ct = ContentType.objects.get_for_model(Entity)
        urb_ids = UserResourceBinding.objects.filter(
            content_type=ct, user=user,
        ).values_list('object_id', flat=True)
        user_groups = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            content_type=ct, group__in=user_groups,
        ).values_list('object_id', flat=True)
        combined_ids = set(urb_ids) | set(grb_ids)
        return Entity.objects.filter(pk__in=combined_ids, family='default', kind='project')
