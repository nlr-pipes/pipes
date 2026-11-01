from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import render_collaborators_partial, user_has_role_on_object, user_is_group_member
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        if not group_id:
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)
        # Attach is scoped to the acting admin's own groups (ADR 0021 §4) — enforced here,
        # not just by the <select>'s contents, so a guessed group id can't be attached.
        if not user_is_group_member(request.user, group):
            error = f'You must be a member of "{group.name}" to attach it.'
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

        ct = ContentType.objects.get_for_model(Catalog)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=catalog.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this catalog.'
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)
