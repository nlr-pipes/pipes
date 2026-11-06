from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.catalog.helpers.utils import render_catalog_group_collaborators


class CatalogGroupAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, cgid, gid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=catalog_group.pk,
        ).delete()

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )
        return render_catalog_group_collaborators(request, catalog_group, template_name=template_name)
