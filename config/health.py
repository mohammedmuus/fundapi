"""Health endpoints for load balancers, container platforms and monitoring."""

from django.db import DatabaseError, connection
from django.http import JsonResponse


def health(request):
    """Liveness: the Django process is running and answering."""
    return JsonResponse({"status": "ok"})


def ready(request):
    """Readiness: the app can reach its database, so it may receive traffic."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "database unavailable"}, status=503)
    return JsonResponse({"status": "ready"})
