from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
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

        catalog = Catalog.objects.create(
            name=name,
            description=description,
            is_public=is_public,
            created_by=request.user,
        )

        admin_role = AccessRole.objects.filter(level=4).order_by('level').first()
        if admin_role:
            ct = ContentType.objects.get_for_model(Catalog)
            UserResourceBinding.objects.get_or_create(
                user=request.user,
                content_type=ct,
                object_id=catalog.pk,
                defaults={'role': admin_role},
            )

        return redirect(reverse('catalog_detail', args=[catalog.pk]))
