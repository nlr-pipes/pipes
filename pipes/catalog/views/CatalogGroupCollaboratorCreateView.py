from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import create_and_bind_group, render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import CatalogGroup

_ADD_URL = 'catalog_group_access_group_create'
_REVOKE_URL = 'catalog_group_access_group_revoke'


class CatalogGroupCollaboratorCreateView(LoginRequiredMixin, View):

    def post(self, request, pk, cgid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return HttpResponseForbidden()

        name = request.POST.get('name', '').strip()
        if not name:
            return render_collaborators_partial(
                request, catalog_group, _ADD_URL, _REVOKE_URL,
                error='Please enter a group name.',
                add_url_prefix_args=[pk],
                revoke_url_prefix_args=[pk],
            )

        description = request.POST.get('description', '').strip()
        create_and_bind_group(request.user, catalog_group, name, description=description or None)

        return render_collaborators_partial(
            request, catalog_group, _ADD_URL, _REVOKE_URL,
            add_url_prefix_args=[pk],
            revoke_url_prefix_args=[pk],
        )
