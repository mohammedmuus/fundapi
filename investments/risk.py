"""Ask the model service whether a saved subscription looks unusual.

Rules:
- Runs only after the subscription is committed, and never changes money or status.
- A short timeout; any failure means "not scored", never an error for the client.
- After a failure the service is skipped for a short while (a simple circuit breaker),
  so a slow model service cannot slow down every request.
- Sends only what the model needs: amount, time and the client's earlier pattern.
  No names, ids or account details leave this app.
"""

import logging
import statistics

import httpx
from django.conf import settings
from django.core.cache import cache
from prometheus_client import Counter

from .models import Subscription

logger = logging.getLogger(__name__)

CIRCUIT_KEY = "risk-service-paused"
HISTORY_LIMIT = 100

RISK_SCORING = Counter(
    "fundapi_risk_scoring_total",
    "Calls to the model service, by result.",
    ["result"],
)


def client_history(subscription):
    """Count and median amount of the client's subscriptions before this one."""
    earlier = (
        Subscription.objects.using("default")
        .filter(client_id=subscription.client_id, created_at__lt=subscription.created_at)
        .order_by("-created_at")
        .values_list("amount", flat=True)[:HISTORY_LIMIT]
    )
    amounts = list(earlier)
    return len(amounts), (statistics.median(amounts) if amounts else 0)


def score_subscription(subscription_id):
    """Score one subscription and store the result. Returns True when it was scored."""
    if not settings.ML_SERVICE_URL:
        return False
    if cache.get(CIRCUIT_KEY):
        RISK_SCORING.labels("skipped").inc()
        return False

    subscription = Subscription.objects.using("default").get(pk=subscription_id)
    prior_count, prior_median = client_history(subscription)
    payload = {
        "amount": str(subscription.amount),
        "created_at": subscription.created_at.isoformat(),
        "prior_count": prior_count,
        "prior_median": str(prior_median),
    }
    try:
        response = httpx.post(
            f"{settings.ML_SERVICE_URL.rstrip('/')}/score",
            json=payload,
            headers={"X-API-Key": settings.ML_SERVICE_API_KEY},
            timeout=settings.ML_SERVICE_TIMEOUT,
        )
        response.raise_for_status()
        result = response.json()
        score, flagged, version = result["score"], result["flagged"], result["model_version"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        cache.set(CIRCUIT_KEY, True, settings.ML_SERVICE_PAUSE_SECONDS)
        RISK_SCORING.labels("failed").inc()
        logger.warning(
            "Risk scoring unavailable for subscription %s: %s",
            subscription_id,
            type(error).__name__,
        )
        return False

    Subscription.objects.filter(pk=subscription_id).update(
        risk_score=float(score),
        risk_flagged=bool(flagged),
        risk_model_version=str(version)[:32],
    )
    RISK_SCORING.labels("flagged" if flagged else "normal").inc()
    return True
