from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import CatalogGroup

_ADD_URL = 'catalog_group_access_group_add'
_REVOKE_URL = 'catalog_group_access_group_revoke'


class CatalogGroupAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, cgid, gid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=catalog_group.pk,
        ).delete()

        return render_collaborators_partial(
            request, catalog_group, _ADD_URL, _REVOKE_URL,
            add_url_prefix_args=[pk],
            revoke_url_prefix_args=[pk],
        )
