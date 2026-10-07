from django.http import HttpResponse


class DisableOptionsMiddleware:
    """Reject HTTP OPTIONS requests before they reach any view.

    Django's generic View class answers OPTIONS automatically with a 200 and
    an ``Allow`` header enumerating every method the view supports. The app
    has no CORS preflight use case, so that behavior only hands scanners free
    method enumeration. Respond with a bare 405 instead.

    NOTE: OPTIONS Enabled would raise vuln issue
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS":
            return HttpResponse(status=405)
        return self.get_response(request)
