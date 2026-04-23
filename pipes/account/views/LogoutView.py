
from django.contrib import messages
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.views.generic import TemplateView


class LogoutView(DjangoLogoutView):
    template_name = 'logout.html'
    next_page = '/'
    http_method_names = ['get', 'post']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['previous_page'] = self.request.META.get('HTTP_REFERER', '/')
        context = self.get_layout_context(context)
        return context

    def dispatch(self, request, *args, **kwargs):
        if request.method == 'POST':
            messages.success(request, 'You have successfully logged out.')
        return super().dispatch(request, *args, **kwargs)

    def get_layout_context(self, context):
        context['left_sidebar_collapsed'] = True
        context['left_sidebar_toggle_icon_hidden'] = True

        context['right_sidebar_expanded'] = False
        context['right_sidebar_toggle_icon_hidden'] = True
        return context
