from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(record, exclude_grb_pk=None):
    """Return True if at least one Admin binding (level >= 4) would remain after exclusion."""
    ct = ContentType.objects.get_for_model(ConfigRecord)

    # Direct Admin bindings (creator auto-binding)
    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk, role__level__gte=4
    ).exists():
        return True

    # Admin via group membership on any bound group (excluding the one being revoked)
    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=record.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=4,
        group__resource_bindings__in=grb_qs,
    ).exists()


class ConfigRecordAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=record.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, record)

        if not _last_admin_check(record, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this record.'
            return _render_collaborators_partial(request, record, error=error)

        binding.delete()
        return _render_collaborators_partial(request, record)
