import logging

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.logo import LogoError, new_logo_file
from pipes.catalog.helpers.visibility import user_can_curate_item
from pipes.catalog.models import CatalogItem

logger = logging.getLogger(__name__)

DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}


class CatalogItemLogoView(LoginRequiredMixin, View):
    """A Curator or Admin at the item's scope sets or removes the item's logo at any
    time, outside the curation flow (ADR 0040 §5). Fields: `logo_file`, `logo_url`,
    `remove=1`; precedence remove > file > URL. The image is downloaded and validated
    before the row lock; a refused logo leaves the current one in place."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, *args, **kwargs):
        item = get_object_or_404(CatalogItem.objects.select_related('entity', 'catalog', 'group'), pk=pk)
        if not user_can_curate_item(request.user, item):
            raise PermissionDenied
        back = redirect(reverse(DETAIL_URL_NAMES[item.entity.kind], kwargs={'pk': item.pk}))
        try:
            if request.POST.get('remove') == '1':
                new_file, message = None, 'The logo was removed.'
            else:
                new_file, message = new_logo_file(request.POST, request.FILES), 'The logo was saved.'
            lifecycle.set_logo(item, request.user, new_file)
        except (LogoError, TransitionError) as exc:
            messages.error(request, exc.message)
            return back
        except Exception:
            # Storage or database failure: log it with the traceback and let Django answer 500.
            logger.exception('Saving the logo of catalog item %s failed', item.pk)
            raise
        messages.success(request, message)
        return back
