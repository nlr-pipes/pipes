"""Lightweight health check endpoint for ALB and container health checks.

Returns 200 with {"status": "ok"} if Django + database are operational.
No auth, no CSRF, no session, no templates - minimal middleware overhead.
"""
from django.db import connection
from django.http import JsonResponse


def health_check(request):
    """Validate Django is running and database is reachable."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception as e:
        return JsonResponse({"status": "error", "detail": str(e)}, status=503)
