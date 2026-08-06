
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.views.generic import TemplateView

from pipes.accounts.models import APIKeyModel


class ApiKeyView(LoginRequiredMixin, TemplateView):
    template_name = 'apikey.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False
        try:
            context['api_key'] = self.request.user.api_key
        except APIKeyModel.DoesNotExist:
            context['api_key'] = None
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action')
        if action == 'generate':
            _, raw_key = APIKeyModel.generate(request.user)
            context = self.get_context_data(**kwargs)
            context['raw_key'] = raw_key
            return self.render_to_response(context)
        if action == 'revoke':
            APIKeyModel.objects.filter(user=request.user).delete()
            return redirect('account_apikey')
        return redirect('account_apikey')
