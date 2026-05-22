from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


def _render_collaborators_partial(request, entity, error=None):
    from pipes.domain.views.EntityOverviewView import _collaborators_context
    ctx = _collaborators_context(request, entity)
    ctx['entity'] = entity
    ctx['error'] = error
    return render(request, 'partials/entity-collaborators.html', ctx)


class EntityAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        entity = get_object_or_404(Entity, pk=pk)
        if not user_has_role_on_object(request.user, entity, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        if not group_id:
            return _render_collaborators_partial(request, entity, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)

        ct = ContentType.objects.get_for_model(Entity)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=entity.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this entity.'
            return _render_collaborators_partial(request, entity, error=error)

        return _render_collaborators_partial(request, entity)
