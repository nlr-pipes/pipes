from django.contrib.auth.views import PasswordResetConfirmView as DjangoPasswordResetConfirmView
from django.urls import reverse_lazy


class PasswordResetConfirmView(DjangoPasswordResetConfirmView):
    template_name = "password-reset-confirm.html"
    success_url = reverse_lazy("account_password_reset_complete")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context
