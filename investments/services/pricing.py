"""Turn pending subscriptions into units at a published NAV."""

import logging
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from funds.models import SUBSCRIPTION_CEILING, FundNav
from investments.models import Holding, Subscription

logger = logging.getLogger(__name__)

UNIT_PLACES = Decimal("0.0001")


class PricingIncomplete(Exception):
    """Raised at the end of a run that left some subscriptions unpriced."""

    def __init__(self, settled: int, unpriced_ids: list[int]):
        self.settled = settled
        self.unpriced_ids = unpriced_ids
        ids = ", ".join(str(subscription_id) for subscription_id in unpriced_ids)
        super().__init__(f"Settled {settled} subscription(s). Not priced, still pending: {ids}.")


def calculate_units(amount: Decimal, nav_per_unit: Decimal) -> Decimal:
    """Units bought for an amount at a NAV, rounded half up to 4 decimal places."""
    return (amount / nav_per_unit).quantize(UNIT_PLACES, rounding=ROUND_HALF_UP)


def price_pending_subscriptions(nav: FundNav) -> int:
    """Settle every pending subscription of the NAV's fund made on or before the NAV date.

    Each subscription is settled in its own transaction with row locks, so a crash or a
    second run never prices the same subscription twice. One that cannot be priced stays
    pending and does not stop the others. Returns how many were settled, or raises
    PricingIncomplete after the last one when any were left.
    """
    if nav.status != FundNav.Status.PUBLISHED:
        raise ValueError("Only a published NAV can be used for pricing.")

    pending_ids = list(
        Subscription.objects.filter(
            fund=nav.fund,
            status=Subscription.Status.PENDING,
            created_at__date__lte=nav.nav_date,
        ).values_list("id", flat=True)
    )

    settled = 0
    unpriced_ids = []
    for subscription_id in pending_ids:
        # Only errors that belong to one record are caught. A lost connection stops the run.
        try:
            with transaction.atomic():
                subscription = Subscription.objects.select_for_update().get(pk=subscription_id)
                if subscription.status != Subscription.Status.PENDING:
                    continue

                # Not the fund's own maximum: a request accepted before staff lowered
                # that maximum is still priced.
                if subscription.amount > SUBSCRIPTION_CEILING:
                    unpriced_ids.append(subscription_id)
                    logger.warning(
                        "Subscription %s not priced: amount above the ceiling", subscription_id
                    )
                    continue

                units = calculate_units(subscription.amount, nav.nav_per_unit)
                holding, _ = Holding.objects.select_for_update().get_or_create(
                    client=subscription.client, fund=nav.fund
                )
                Holding.objects.filter(pk=holding.pk).update(units=F("units") + units)

                subscription.units = units
                subscription.nav = nav
                subscription.status = Subscription.Status.SETTLED
                subscription.settled_at = timezone.now()
                subscription.save(update_fields=["units", "nav", "status", "settled_at"])
        except (ArithmeticError, ValidationError, DataError, IntegrityError) as error:
            unpriced_ids.append(subscription_id)
            # The error text can hold the row's values, so only its class is logged.
            logger.warning("Subscription %s not priced: %s", subscription_id, type(error).__name__)
        else:
            settled += 1

    if unpriced_ids:
        raise PricingIncomplete(settled, unpriced_ids)
    return settled
