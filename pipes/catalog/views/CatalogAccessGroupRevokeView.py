from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import last_admin_check, render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Catalog)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=catalog.pk
        ).first()

        if binding is None:
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)

        if not last_admin_check(catalog, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this catalog.'
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

        binding.delete()
        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)
