"""Create made-up clients and subscriptions for practice and machine learning work.

Refuses to run unless DEBUG is True and ALLOW_PRACTICE_SEED=yes is set, so it can never
write fake data into staging or production.
"""

import math
import os
import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from funds.models import Fund
from investments.models import Subscription

FUNDS = [
    ("ICASH", "iCash Fund", Decimal("100000.00"), Decimal("10000.00")),
    ("IGROW", "iGrowth Fund", Decimal("250000.00"), Decimal("50000.00")),
    ("IBOND", "iBond Fund", Decimal("500000.00"), Decimal("100000.00")),
]


class Command(BaseCommand):
    help = "Create practice clients and subscriptions (laptop only)."

    def add_arguments(self, parser):
        parser.add_argument("--clients", type=int, default=200)
        parser.add_argument("--subscriptions", type=int, default=3000)
        parser.add_argument("--days", type=int, default=90)
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args, **options):
        if not settings.DEBUG or os.environ.get("ALLOW_PRACTICE_SEED") != "yes":
            raise CommandError(
                "Refusing to create practice data. This needs DEBUG=True and "
                "ALLOW_PRACTICE_SEED=yes, and must never run on staging or production."
            )

        # A fixed seed gives the same data every time, so results can be compared.
        # This generator is for practice data only, never for anything security related.
        rng = random.Random(options["seed"])  # noqa: S311 # nosec B311
        now = timezone.now()

        with transaction.atomic():
            funds = []
            for code, name, initial, subsequent in FUNDS:
                fund, _ = Fund.objects.get_or_create(
                    code=code,
                    defaults={
                        "name": name,
                        "min_initial_amount": initial,
                        "min_subsequent_amount": subsequent,
                    },
                )
                funds.append(fund)

            user_model = get_user_model()
            clients = []
            for number in range(1, options["clients"] + 1):
                user, created = user_model.objects.get_or_create(username=f"practice{number:04d}")
                if created:
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
                # Each client has a typical amount; most of their subscriptions stay near it.
                typical = math.exp(rng.uniform(math.log(150_000), math.log(5_000_000)))
                clients.append((user, typical))

            subscriptions = []
            created_times = []
            for number in range(options["subscriptions"]):
                user, typical = rng.choice(clients)
                fund = rng.choice(funds)
                amount = typical * rng.lognormvariate(0, 0.35)
                hour = rng.choice(range(7, 20))
                if rng.random() < 0.02:
                    # About 2 percent are unusual: far above the client's habit, at night.
                    amount = typical * rng.uniform(15, 40)
                    hour = rng.choice([0, 1, 2, 3, 4])
                amount = max(amount, float(fund.min_subsequent_amount))
                when = now - timedelta(days=rng.uniform(0, options["days"]))
                when = when.replace(hour=hour, minute=rng.randrange(60))
                subscriptions.append(
                    Subscription(
                        client=user,
                        fund=fund,
                        amount=Decimal(f"{amount:.2f}"),
                        idempotency_key=f"seed-{options['seed']}-{number}",
                        status=Subscription.Status.SETTLED,
                    )
                )
                created_times.append(when)

            saved = Subscription.objects.bulk_create(subscriptions, ignore_conflicts=True)
            # created_at uses auto_now_add, so the realistic times are written afterwards.
            keys = {s.idempotency_key: t for s, t in zip(subscriptions, created_times, strict=True)}
            rows = list(
                Subscription.objects.filter(idempotency_key__in=keys).only("id", "idempotency_key")
            )
            for row in rows:
                row.created_at = keys[row.idempotency_key]
            Subscription.objects.bulk_update(rows, ["created_at"], batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Practice data ready: {len(clients)} clients, {len(saved)} subscriptions "
                "(already existing ones are kept, not duplicated)."
            )
        )
