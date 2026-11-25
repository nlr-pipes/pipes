from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.generic.edit import FormView

from pipes.accounts.forms import RegistrationForm
from pipes.accounts.tokens import account_activation_token

_INVITE_PREFILL_KEY = "_invite_prefill"


def send_activation_email(request, user):
    """Send the account-activation email to `user`.

    Reusable against any inactive `User` row, not just one `form.save()` just
    created — e.g. the invite-landing "resend activation" flow.
    """
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = account_activation_token.make_token(user)
    protocol = "https" if request.is_secure() else "http"
    domain = request.get_host()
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


class RegisterView(FormView):
    template_name = "register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("account_register_confirm")

    def get_initial(self):
        initial = super().get_initial()
        prefill = self.request.session.get(_INVITE_PREFILL_KEY)
        if prefill:
            initial.update(
                {
                    "email": prefill.get("email", ""),
                    "first_name": prefill.get("first_name", ""),
                    "last_name": prefill.get("last_name", ""),
                    "organization": prefill.get("organization", ""),
                }
            )
        return initial

    def form_valid(self, form):
        user = form.save()
        self._send_activation_email(user)
        self.request.session.pop(_INVITE_PREFILL_KEY, None)
        return super().form_valid(form)

    def _send_activation_email(self, user):
        send_activation_email(self.request, user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_hidden"] = True
        context["right_sidebar_hidden"] = True
        context["invite_prefill_active"] = bool(self.request.session.get(_INVITE_PREFILL_KEY))
        return context
