from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic.edit import FormView

from pipes.accounts.forms import RegistrationForm
from pipes.accounts.tokens import account_activation_token


class RegisterView(FormView):
    template_name = "register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("account_register_confirm")

    def form_valid(self, form):
        user = form.save()
        self._send_activation_email(user)
        return super().form_valid(form)

    def _send_activation_email(self, user):
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        protocol = "https" if self.request.is_secure() else "http"
        domain = self.request.get_host()
        context = {
            "uid": uid,
            "token": token,
            "protocol": protocol,
            "domain": domain,
            "expiry_days": settings.PASSWORD_RESET_TIMEOUT // 86400,
        }
        subject = render_to_string("activation-email-subject.txt", context).strip()
        body = render_to_string("activation-email-body.txt", context)
        send_mail(subject, body, None, [user.email])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_toggle_icon_hidden"] = True
        context["left_sidebar_collapsed"] = True
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
