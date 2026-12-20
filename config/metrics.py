"""Prometheus metrics for fundapi.

Gunicorn runs several worker processes. When PROMETHEUS_MULTIPROC_DIR is set, each worker
writes its numbers into that folder and /metrics/ adds them up across all workers.
Labels hold only a small, fixed set of values (method, URL pattern, status, fund code),
never raw paths, user ids or amounts, so the number of series stays small.
"""

import hmac
import os
import time

from django.conf import settings
from django.http import Http404, HttpResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)

KNOWN_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}

REQUESTS = Counter(
    "fundapi_http_requests_total",
    "HTTP requests handled, by method, URL pattern and status code.",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "fundapi_http_request_duration_seconds",
    "Time taken to handle a request, by method and URL pattern.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
SUBSCRIPTIONS_CREATED = Counter(
    "fundapi_subscriptions_created_total",
    "Subscriptions saved to the database, by fund code.",
    ["fund"],
)


class MetricsMiddleware:
    """Counts every request and measures how long it took."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        response = self.get_response(request)
        match = getattr(request, "resolver_match", None)
        # DRF router patterns look like "api/v1/funds/$"; drop the regex anchors.
        route = match.route.replace("^", "").rstrip("$") if match else "unmatched"
        if route != "metrics/":
            method = request.method if request.method in KNOWN_METHODS else "OTHER"
            LATENCY.labels(method, route).observe(time.perf_counter() - started)
            REQUESTS.labels(method, route, str(response.status_code)).inc()
        return response


def metrics_view(request):
    """Serves metrics to Prometheus only. Anyone without the token gets a plain 404."""
    token = settings.METRICS_TOKEN
    supplied = request.headers.get("Authorization", "")
    if not token or not hmac.compare_digest(supplied, f"Bearer {token}"):
        raise Http404
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    else:
        registry = REGISTRY
    return HttpResponse(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
