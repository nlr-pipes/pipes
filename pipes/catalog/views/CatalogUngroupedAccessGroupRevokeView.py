from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.catalog.helpers.utils import render_catalog_ungrouped_collaborators


class CatalogUngroupedAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        scope = get_object_or_404(CatalogUngroupedScope, catalog=catalog)

        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=scope.pk,
        ).delete()

        return render_catalog_ungrouped_collaborators(request, catalog)
