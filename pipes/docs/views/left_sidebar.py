import json

from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.views import View

from pipes.docs.models import DocsMenu, DocsMenuItem, FullDoc


def _get_or_create_menu():
    menu, _ = DocsMenu.objects.get_or_create(name='Main', defaults={'slug': 'main'})
    return menu


def _render_items(request):
    menu = _get_or_create_menu()
    items = menu.menuitems.select_related('link').order_by('sort_order')
    return render(request, 'partials/left-sidebar-items.html', {'menuitems': items})


class LeftPagesView(View):
    def get(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        pages = FullDoc.objects.filter(live=True).order_by('title')
        return render(request, 'partials/left-sidebar-items.html', {
            'full_doc_pages': pages,
            'chooser_only': True,
        })


class LeftItemCreateView(View):
    def post(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        name = request.POST.get('name', '').strip()
        page_id = request.POST.get('page_id')
        if not name or not page_id:
            return HttpResponse('Missing name or page_id', status=400)
        try:
            page = FullDoc.objects.get(pk=page_id, live=True)
        except FullDoc.DoesNotExist:
            return HttpResponse('FullDoc not found', status=404)
        menu = _get_or_create_menu()
        max_order = menu.menuitems.count()
        DocsMenuItem.objects.create(name=name, link=page, page=menu, sort_order=max_order)
        return _render_items(request)


class LeftItemReorderView(View):
    def patch(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        try:
            data = json.loads(request.body)
            order = data.get('order', [])
        except (json.JSONDecodeError, AttributeError):
            return HttpResponse('Invalid JSON', status=400)
        for index, item_id in enumerate(order):
            DocsMenuItem.objects.filter(pk=item_id).update(sort_order=index)
        return _render_items(request)


class LeftItemDeleteView(View):
    def delete(self, request, item_id):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        DocsMenuItem.objects.filter(pk=item_id).delete()
        return _render_items(request)
