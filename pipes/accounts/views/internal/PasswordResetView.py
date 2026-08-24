from django.contrib.auth.views import PasswordResetView as DjangoPasswordResetView
from django.urls import reverse_lazy


class PasswordResetView(DjangoPasswordResetView):
    template_name = "password-reset.html"
    email_template_name = "password-reset-email-body.txt"
    subject_template_name = "password-reset-email-subject.txt"
    success_url = reverse_lazy("account_password_reset_done")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        return context
