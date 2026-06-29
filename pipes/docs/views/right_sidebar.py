from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.views import View

from pipes.docs.models import SideDoc, ViewSideDocBinding


class RightPagesView(View):
    def get(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_pages': pages,
            'chooser_only': True,
        })


class RightBindingUpsertView(View):
    def post(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        view_name = request.POST.get('view_name', '').strip()
        page_id = request.POST.get('page_id')
        if not view_name or not page_id:
            return HttpResponse('Missing view_name or page_id', status=400)
        try:
            page = SideDoc.objects.get(pk=page_id, live=True)
        except SideDoc.DoesNotExist:
            return HttpResponse('SideDoc not found', status=404)
        ViewSideDocBinding.objects.update_or_create(
            view_name=view_name,
            defaults={'page': page},
        )
        binding = ViewSideDocBinding.objects.select_related('page').get(view_name=view_name)
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_page': binding.page,
            'side_doc_view_name': view_name,
            'side_doc_pages': pages,
        })


class RightBindingDeleteView(View):
    def delete(self, request, view_name):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        ViewSideDocBinding.objects.filter(view_name=view_name).delete()
        pages = SideDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/right-sidebar-content.html', {
            'side_doc_page': None,
            'side_doc_view_name': view_name,
            'side_doc_pages': pages,
        })
