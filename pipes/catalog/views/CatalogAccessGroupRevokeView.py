from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import last_admin_check, user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import render_catalog_collaborators


class CatalogAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )

        ct = ContentType.objects.get_for_model(Catalog)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=catalog.pk
        ).first()

        if binding is None:
            return render_catalog_collaborators(request, catalog, template_name=template_name)

        if not last_admin_check(catalog, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this catalog.'
            return render_catalog_collaborators(request, catalog, error=error, template_name=template_name)

        binding.delete()
        return render_catalog_collaborators(request, catalog, template_name=template_name)
