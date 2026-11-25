from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import last_admin_check, mirror_group_binding_revoke, render_collaborators_partial, user_has_role_on_object
from pipes.config.models import ConfigRecord

_ADD_URL = 'config_record_access_group_add'
_REVOKE_URL = 'config_record_access_group_revoke'

CATALOG_CONTEXT_KINDS = ('catalog_model', 'catalog_dataset')


class ConfigRecordAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=5):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=record.pk
        ).first()

        if binding is None:
            return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL)

        if not last_admin_check(record, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this record.'
            return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL, error=error)

        group = binding.group
        binding.delete()

        if record.context_kind in CATALOG_CONTEXT_KINDS:
            mirror_group_binding_revoke(group, record.entities.all())

        return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL)
