"""Score recent subscriptions that have no risk result yet.

Used after the model service was down, or after a new model is deployed.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from investments.models import Subscription
from investments.risk import score_subscription


class Command(BaseCommand):
    help = "Ask the model service to score recent unscored subscriptions."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7)
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **options):
        since = timezone.now() - timedelta(days=options["days"])
        ids = list(
            Subscription.objects.using("default")
            .filter(risk_score__isnull=True, created_at__gte=since)
            .order_by("created_at")
            .values_list("id", flat=True)[: options["limit"]]
        )
        scored = 0
        for subscription_id in ids:
            if score_subscription(subscription_id):
                scored += 1
            else:
                # Service off or paused: stop instead of hammering it.
                break
        self.stdout.write(f"Scored {scored} of {len(ids)} unscored subscriptions.")
