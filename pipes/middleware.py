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


class HealthCheckMiddleware:
    """Answer ``/health/`` before any host or HTTPS check.

    A load balancer (AWS ALB) sends the target's private IP as ``Host`` and a container check sends
    ``localhost:8000``; neither is in ``DJANGO_ALLOWED_HOSTS``, so Django would answer 400
    (``DisallowedHost``), and a plain-HTTP probe would get the HTTPS redirect. Only this one path (with or without
    the trailing slash) is served here, and only for GET and HEAD; every other path keeps the full host validation.
    Must come first in ``MIDDLEWARE``: ``SecurityMiddleware`` redirects and ``CommonMiddleware``
    validates the host.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info in ("/health/", "/health") and request.method in ("GET", "HEAD"):
            from pipes.health import health_check
            return health_check(request)
        return self.get_response(request)
