from django.contrib.auth.views import PasswordResetCompleteView as DjangoPasswordResetCompleteView


class PasswordResetCompleteView(DjangoPasswordResetCompleteView):
    template_name = "password-reset-complete.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context
