from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity
from pipes.registry.models import ValidatorEntry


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
                item = dict(item)  # copy so we don't mutate cached data
                item['entity_pk'] = entity.pk
                item['entity_name'] = v.metadata.get('name', '')
                items.append(item)
        # Sort by 'date' key if present, else by entity_name
        if items and 'date' in items[0]:
            items.sort(key=lambda x: x.get('date', ''))
        else:
            items.sort(key=lambda x: x.get('entity_name', ''))
        ctx['items'] = items
        ctx['family'] = family
        ctx['kind'] = kind
        ctx['attr'] = attr
        ctx['validator_entry'] = ValidatorEntry.objects.filter(family=family).first()

        # Build nav_items for left sidebar
        validator_entry = ctx['validator_entry']
        nav_items = []
        if validator_entry:
            for e in validator_entry.entities:
                nav_items.append({
                    'family': family,
                    'kind': e['kind'],
                    'label': e['label'],
                    'icon': e['icon'],
                    'attrs': [
                        {'attr': a['attr'], 'label': a['label'], 'icon': a['icon']}
                        for a in e.get('attrs', [])
                    ],
                })
        ctx['nav_items'] = nav_items
        # entity is None for this view (no single entity context)
        ctx['entity'] = None

        return ctx

    def _accessible_entities(self, family, kind):
        user = self.request.user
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
