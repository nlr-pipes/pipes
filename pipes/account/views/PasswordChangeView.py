from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import PasswordChangeView as DjangoPasswordChangeView
from django.urls import reverse_lazy


class PasswordChangeView(LoginRequiredMixin, DjangoPasswordChangeView):
    template_name = 'password-change.html'
    success_url = reverse_lazy('account_password_change')

    def form_valid(self, form):
        messages.success(self.request, 'Your password has been updated successfully.')
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False
        return context
