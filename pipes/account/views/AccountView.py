
from django.views.generic import TemplateView


class AccountView(TemplateView):
    template_name = 'detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Sidebar config
        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_expanded'] = False

        return context
