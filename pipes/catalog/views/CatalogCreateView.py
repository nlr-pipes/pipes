from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.catalog.models import Catalog


class CatalogCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        return render(request, 'catalog-create.html', {})

    def post(self, request, *args, **kwargs):
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        is_public = request.POST.get('is_public') == 'on'

        errors = {}
        if not name:
            errors['name'] = 'Name is required.'

        if errors:
            return render(request, 'catalog-create.html', {'errors': errors, 'post': request.POST})

        # The post_save signal in signals.py (bind_catalog_creator) automatically
        # creates the Admin UserResourceBinding for the catalog creator.
        catalog = Catalog.objects.create(
            name=name,
            description=description,
            is_public=is_public,
            created_by=request.user,
        )

        return redirect(reverse('catalog_detail', args=[catalog.pk]))
