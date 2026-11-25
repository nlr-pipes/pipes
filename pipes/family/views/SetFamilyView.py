from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from pipes.family.helpers.section_family import mark_family_switched
from pipes.family.models import Family


class SetFamilyView(LoginRequiredMixin, View):
    http_method_names = ['post']

    def post(self, request):
        name = request.POST.get('family', '').strip()
        if Family.objects.filter(name=name).exists():
            request.session['active_family'] = name
        redirect_to = request.META.get('HTTP_REFERER', '/')
        if not url_has_allowed_host_and_scheme(redirect_to, allowed_hosts={request.get_host()}):
            redirect_to = '/'
        # Lets a section landing page keep the family just chosen on it.
        mark_family_switched(request, redirect_to)
        return redirect(redirect_to)
