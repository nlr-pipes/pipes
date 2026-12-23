import logging

from django.core.exceptions import DisallowedHost
from django.http import HttpResponse

logger = logging.getLogger(__name__)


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
    A 400 caused by a host that is not allowed is logged once with the request's method, path and
    host (``_log_rejected_host``). Must come first in ``MIDDLEWARE``: ``SecurityMiddleware``
    redirects and ``CommonMiddleware`` validates the host.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info in ("/health/", "/health") and request.method in ("GET", "HEAD"):
            from pipes.health import health_check
            return health_check(request)
        response = self.get_response(request)
        if response.status_code == 400:
            self._log_rejected_host(request)
        return response

    @staticmethod
    def _log_rejected_host(request):
        """Name the request behind a ``DisallowedHost`` 400, which Django logs without its path:
        the method, path and host tell a load balancer or sidecar probe from a real visitor."""
        try:
            request.get_host()
        except DisallowedHost:
            logger.warning(
                "Host not allowed: %s %s Host=%r from %s (X-Forwarded-For=%r)",
                request.method, request.path_info, request.META.get("HTTP_HOST", ""),
                request.META.get("REMOTE_ADDR", ""), request.META.get("HTTP_X_FORWARDED_FOR", ""),
            )
