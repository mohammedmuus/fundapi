from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from funds.models import Fund, FundNav
from investments.models import Holding, Subscription
from investments.services.pricing import calculate_units, price_pending_subscriptions


class CalculateUnitsTests(TestCase):
    def test_rounds_half_up_to_four_places(self):
        units = calculate_units(Decimal("250000.00"), Decimal("1.4823"))
        self.assertEqual(units, Decimal("168656.8171"))

    def test_rounds_up_when_fifth_decimal_is_five_or_more(self):
        units = calculate_units(Decimal("150000.00"), Decimal("1.4823"))
        self.assertEqual(units, Decimal("101194.0903"))


class PricePendingSubscriptionsTests(TestCase):
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.user = get_user_model().objects.create_user(username="client1")
        self.nav = FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate(),
            nav_per_unit=Decimal("1.4823"),
            status=FundNav.Status.PUBLISHED,
        )
        self.subscription = Subscription.objects.create(
            client=self.user, fund=self.fund, amount=Decimal("250000.00"), idempotency_key="k1"
        )

    def test_settles_subscription_and_credits_holding(self):
        settled = price_pending_subscriptions(self.nav)
        self.subscription.refresh_from_db()
        holding = Holding.objects.get(client=self.user, fund=self.fund)
        self.assertEqual(settled, 1)
        self.assertEqual(self.subscription.status, Subscription.Status.SETTLED)
        self.assertEqual(self.subscription.units, Decimal("168656.8171"))
        self.assertEqual(holding.units, Decimal("168656.8171"))

    def test_second_run_does_not_credit_twice(self):
        price_pending_subscriptions(self.nav)
        settled_again = price_pending_subscriptions(self.nav)
        holding = Holding.objects.get(client=self.user, fund=self.fund)
        self.assertEqual(settled_again, 0)
        self.assertEqual(holding.units, Decimal("168656.8171"))

    def test_refuses_draft_nav(self):
        draft_nav = FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate() + timedelta(days=1),
            nav_per_unit=Decimal("1.4823"),
            status=FundNav.Status.DRAFT,
        )
        with self.assertRaises(ValueError):
            price_pending_subscriptions(draft_nav)

    def test_largest_amount_at_lowest_nav_fits_units_and_holding(self):
        lowest_nav = FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate() + timedelta(days=1),
            nav_per_unit=Decimal("0.0001"),
            status=FundNav.Status.PUBLISHED,
        )
        self.subscription.amount = Decimal("1000000000.00")
        self.subscription.save()
        settled = price_pending_subscriptions(lowest_nav)
        self.subscription.refresh_from_db()
        holding = Holding.objects.get(client=self.user, fund=self.fund)
        self.assertEqual(settled, 1)
        self.assertEqual(self.subscription.status, Subscription.Status.SETTLED)
        self.assertEqual(self.subscription.units, Decimal("10000000000000.0000"))
        self.assertEqual(holding.units, Decimal("10000000000000.0000"))
