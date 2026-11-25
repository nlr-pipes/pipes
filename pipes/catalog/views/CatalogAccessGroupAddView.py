from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object, user_is_group_member
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import render_catalog_collaborators


class CatalogAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )

        group_id = request.POST.get('group_id')
        if not group_id:
            return render_catalog_collaborators(
                request, catalog, error='Please select a group.', template_name=template_name
            )
        group = get_object_or_404(AccessGroup, pk=group_id)
        # Attach is scoped to the acting admin's own groups (ADR 0021 §4) — enforced here,
        # not just by the <select>'s contents, so a guessed group id can't be attached.
        if not user_is_group_member(request.user, group):
            error = f'You must be a member of "{group.name}" to attach it.'
            return render_catalog_collaborators(request, catalog, error=error, template_name=template_name)

        ct = ContentType.objects.get_for_model(Catalog)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=catalog.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this catalog.'
            return render_catalog_collaborators(request, catalog, error=error, template_name=template_name)

        return render_catalog_collaborators(request, catalog, template_name=template_name)
