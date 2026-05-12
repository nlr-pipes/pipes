
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class AccountView(LoginRequiredMixin, TemplateView):
    template_name = 'account-detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False

        profile = getattr(self.request.user, 'account', None)
        context['profile'] = profile
        context['organization'] = profile.organization if profile else None

        return context
