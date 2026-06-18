from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.views import View

from pipes.family.models import Family


class SetFamilyView(LoginRequiredMixin, View):
    http_method_names = ['post']

    def post(self, request):
        name = request.POST.get('family', '').strip()
        if Family.objects.filter(name=name).exists():
            request.session['active_family'] = name
        redirect_to = request.META.get('HTTP_REFERER', '/')
        return redirect(redirect_to)
