from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.views import View


class UserSearchView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        q = request.GET.get('q', '').strip()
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
