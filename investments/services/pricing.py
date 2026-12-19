"""Turn pending subscriptions into units at a published NAV."""

from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from funds.models import FundNav
from investments.models import Holding, Subscription

UNIT_PLACES = Decimal("0.0001")


def calculate_units(amount: Decimal, nav_per_unit: Decimal) -> Decimal:
    """Units bought for an amount at a NAV, rounded half up to 4 decimal places."""
    return (amount / nav_per_unit).quantize(UNIT_PLACES, rounding=ROUND_HALF_UP)


def price_pending_subscriptions(nav: FundNav) -> int:
    """Settle every pending subscription of the NAV's fund made on or before the NAV date.

    Each subscription is settled in its own transaction with row locks, so a crash or a
    second run never prices the same subscription twice. Returns how many were settled.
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
    for subscription_id in pending_ids:
        with transaction.atomic():
            subscription = Subscription.objects.select_for_update().get(pk=subscription_id)
            if subscription.status != Subscription.Status.PENDING:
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
            settled += 1

    return settled
