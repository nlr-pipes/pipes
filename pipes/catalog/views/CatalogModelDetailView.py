from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.utils import get_visible_entries


class CatalogModelDetailView(View):
    def get(self, request, pk, *args, **kwargs):
        get_object_or_404(get_visible_entries(request.user, 'catalog_model'), pk=pk)
        return redirect(reverse('catalog_model_list'))
