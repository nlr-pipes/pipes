from pipes.domain.models import Entity


class EntityContextMixin:
    def get_entity(self):
        entity_id = self.request.GET.get('k')
        if not entity_id:
            return None
        return Entity.objects.filter(pk=entity_id).first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['entity'] = self.get_entity()
        return context
