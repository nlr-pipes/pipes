from django.http import HttpResponse
from django.views import View


class ActivateView(View):
    def get(self, request, uidb64, token):
        return HttpResponse("stub")
