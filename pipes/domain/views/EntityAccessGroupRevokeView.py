from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.views.EntityAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(entity, exclude_grb_pk=None):
    ct = ContentType.objects.get_for_model(Entity)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk, role__level__gte=4
    ).exists():
        return True

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=entity.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=4,
        group__resource_bindings__in=grb_qs,
    ).exists()


class EntityAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        entity = get_object_or_404(Entity, pk=pk)
        if not user_has_role_on_object(request.user, entity, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Entity)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=entity.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, entity)

        if not _last_admin_check(entity, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this entity.'
            return _render_collaborators_partial(request, entity, error=error)

        binding.delete()
        return _render_collaborators_partial(request, entity)
