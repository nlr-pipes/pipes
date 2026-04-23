

from django.views.generic import TemplateView


class PasswordChangeView(TemplateView):
    template_name = 'password-change.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['user'] = self.request.user
        return context
