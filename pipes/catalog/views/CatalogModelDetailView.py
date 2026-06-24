from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.models import CatalogEntry


class CatalogModelDetailView(View):
    def get(self, request, pk, *args, **kwargs):
        get_object_or_404(CatalogEntry, pk=pk, entity__kind='catalog_model')
        return redirect(reverse('catalog_model_list'))
