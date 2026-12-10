from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.views import View


class UserSearchView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        # Searching users would let anyone browse the user list: superusers only.
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        q = (request.GET.get('q') or request.GET.get('email') or '').strip()
        if not q:
            if request.headers.get('HX-Request'):
                return render(request, 'access-user-search-results.html', {'users': []})
            return JsonResponse([], safe=False)
        users = (
            User.objects.filter(
                Q(username__istartswith=q) | Q(email__istartswith=q),
                is_active=True,
            )
            .order_by('username')[:20]
        )
        if request.headers.get('HX-Request'):
            return render(request, 'access-user-search-results.html', {'users': users})
        data = [{'id': u.pk, 'username': u.username, 'email': u.email} for u in users]
        return JsonResponse(data, safe=False)
