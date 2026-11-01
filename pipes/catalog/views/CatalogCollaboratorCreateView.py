from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import create_and_bind_group, render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogCollaboratorCreateView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        name = request.POST.get('name', '').strip()
        if not name:
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error='Please enter a group name.')

        description = request.POST.get('description', '').strip()
        create_and_bind_group(request.user, catalog, name, description=description or None)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)
