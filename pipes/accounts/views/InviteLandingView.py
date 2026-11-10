from django.http import HttpResponse
from django.views import View


class InviteLandingView(View):
    """Landing page for an invitation link (`/account/invite/<token>/`).

    Minimal stub so `reverse('account_invite_landing')` resolves; fleshed
    out with real accept/register behavior in a later task.
    """

    def get(self, request, token, *args, **kwargs):
        return HttpResponse('stub')
