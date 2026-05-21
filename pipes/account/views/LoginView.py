
from django.contrib import messages
from django.contrib.auth.views import LoginView as DjangoLoginView


class LoginView(DjangoLoginView):
    template_name = 'login.html'
    redirect_authenticated_user = True

    def get_success_url(self):
        return self.get_redirect_url() or '/workspace/'

    def form_valid(self, form):
        messages.success(self.request, 'You have successfully logged in.')
        return super().form_valid(form)

    def form_invalid(self, form):
        context = self.get_context_data(form=form, login_error='Invalid username or password.')
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context['left_sidebar_toggle_icon_hidden'] = True
        context['left_sidebar_collapsed'] = True
        context['right_sidebar_hidden'] = True

        return context
