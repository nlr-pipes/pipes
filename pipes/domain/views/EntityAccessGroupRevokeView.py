from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import last_admin_check, mirror_group_binding_revoke, render_collaborators_partial, user_has_role_on_object
from pipes.domain.models import Entity

_ADD_URL = 'entity_access_group_add'
_REVOKE_URL = 'entity_access_group_revoke'

CATALOG_CONTEXT_KINDS = ('catalog_model', 'catalog_dataset')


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
            return render_collaborators_partial(request, entity, _ADD_URL, _REVOKE_URL)

        if not last_admin_check(entity, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this entity.'
            return render_collaborators_partial(request, entity, _ADD_URL, _REVOKE_URL, error=error)

        group = binding.group
        binding.delete()

        mirror_group_binding_revoke(group, entity.configs.filter(context_kind__in=CATALOG_CONTEXT_KINDS))

        return render_collaborators_partial(request, entity, _ADD_URL, _REVOKE_URL)
