from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import create_and_bind_group, user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.catalog.helpers.utils import render_catalog_ungrouped_collaborators


class CatalogUngroupedCollaboratorCreateView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        name = request.POST.get('name', '').strip()
        if not name:
            return render_catalog_ungrouped_collaborators(request, catalog, error='Please enter a group name.')

        scope, _ = CatalogUngroupedScope.objects.get_or_create(catalog=catalog)
        description = request.POST.get('description', '').strip()
        create_and_bind_group(request.user, scope, name, description=description or None)

        return render_catalog_ungrouped_collaborators(request, catalog)
