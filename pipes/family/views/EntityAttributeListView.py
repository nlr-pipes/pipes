from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity
from pipes.family.views.EntityOverviewView import _nav_items_for_family
from pipes.family.models import Family


def _normalize_date(value):
    """Truncate ISO datetime to yyyy-mm-dd string."""
    if isinstance(value, str) and len(value) >= 10:
        return value[:10]
    return value


class EntityAttributeListView(LoginRequiredMixin, TemplateView):
    template_name = 'entity-attribute-list.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        family = self.kwargs['family']
        kind = self.kwargs['kind']
        attr = self.kwargs['attr']
        entities = self._accessible_entities(family, kind)
        items = []
        for entity in entities:
            v = entity.current_version
            if not v:
                continue
            for item in v.metadata.get(attr, []):
                item = dict(item)
                if 'date' in item:
                    item['date'] = _normalize_date(item['date'])
                item['entity_pk'] = entity.pk
                item['entity_name'] = v.metadata.get('name', '')
                items.append(item)

        has_date = any('date' in i for i in items)
        if has_date:
            items.sort(key=lambda x: (x.get('date') or '', x.get('entity_name', '')))
            today = date.today().isoformat()
            ctx['upcoming_items'] = [i for i in items if (i.get('date') or '') >= today]
            ctx['completed_items'] = [i for i in items if (i.get('date') or '') < today]
        else:
            items.sort(key=lambda x: x.get('entity_name', ''))

        ctx['items'] = items
        ctx['has_date_split'] = has_date
        ctx['family'] = family
        ctx['kind'] = kind
        ctx['attr'] = attr
        ctx['family_obj'] = Family.objects.filter(name=family).first()
        ctx['nav_items'] = _nav_items_for_family(family)
        ctx['entity'] = None

        return ctx

    def _accessible_entities(self, family, kind):
        user = self.request.user
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind=kind)
        ct = ContentType.objects.get_for_model(Entity)
        urb_ids = UserResourceBinding.objects.filter(
            content_type=ct, user=user
        ).values_list('object_id', flat=True)
        user_groups = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            content_type=ct, group__in=user_groups
        ).values_list('object_id', flat=True)
        combined_ids = set(urb_ids) | set(grb_ids)
        return Entity.objects.filter(pk__in=combined_ids, family=family, kind=kind)
