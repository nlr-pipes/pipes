from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import create_and_bind_group, user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import render_catalog_collaborators


class CatalogCollaboratorCreateView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )

        name = request.POST.get('name', '').strip()
        if not name:
            return render_catalog_collaborators(
                request, catalog, error='Please enter a group name.', template_name=template_name
            )

        description = request.POST.get('description', '').strip()
        create_and_bind_group(request.user, catalog, name, description=description or None)

        return render_catalog_collaborators(request, catalog, template_name=template_name)
