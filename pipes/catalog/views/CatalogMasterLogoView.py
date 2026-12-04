from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers.logo import LogoError, new_logo_file
from pipes.catalog.helpers.logo import remove_master_logo, set_master_logo
from pipes.catalog.helpers.visibility import user_can_edit_master
from pipes.domain.models import Entity

MASTER_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master',
    'catalog_dataset': 'mycatalog_dataset_master',
}


class CatalogMasterLogoView(LoginRequiredMixin, View):
    """An Editor of a master sets or removes its logo from the master page (ADR 0040 §5).
    Fields: `logo_file`, `logo_url`, `remove=1`; precedence remove > file > URL. The image is
    validated or downloaded before anything is written; a refused logo changes nothing.
    No new EntityVersion and no catalog copy changes."""

    http_method_names = ['post', 'options']

    def post(self, request, entity_pk, kind, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        if not entity.is_active:
            raise Http404
        if not user_can_edit_master(request.user, entity):
            raise PermissionDenied
        back = redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))
        if request.POST.get('remove') == '1':
            if remove_master_logo(entity, request.user):
                messages.success(request, 'The logo was removed from the master.')
            else:
                messages.error(request, 'This master has no logo to remove.')
            return back
        try:
            file = new_logo_file(request.POST, request.FILES)
        except LogoError as exc:
            messages.error(request, exc.message)
            return back
        if request.FILES.get('logo_file') is not None:
            set_master_logo(entity, request.user, file, build_url=self._absolute_url_builder(request))
        else:
            set_master_logo(entity, request.user, file, url=request.POST.get('logo_url', '').strip())
        messages.success(request, 'The logo was saved to the master. Catalog copies keep their own '
                                  'logo until a Curator pulls in the master.')
        return back

    @staticmethod
    def _absolute_url_builder(request):
        def build_url(url):
            return url if urlsplit(url).scheme else request.build_absolute_uri(url)
        return build_url
