# Checks which requests a NAV may price: those of its own fund, made by the end of its date.
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase

from funds.models import Fund, FundNav
from investments.models import Holding, Subscription
from investments.services.pricing import price_pending_subscriptions

# Written out here so that a changed project setting makes these tests fail.
DAR_ES_SALAAM = ZoneInfo("Africa/Dar_es_Salaam")

NAV_DATE = date(2026, 3, 11)
DAY_BEFORE = date(2026, 3, 10)
DAY_AFTER = date(2026, 3, 12)
NOON = time(12, 0)


# Creates two funds, and the helpers that the test classes below share.
class PricingScopeTestCase(TestCase):
    def setUp(self):
        self.icash = self.open_fund("ICASH")
        self.igrowth = self.open_fund("IGROWTH")

    # Creates a fund that accepts every amount used here.
    def open_fund(self, code):
        return Fund.objects.create(
            code=code,
            name=f"{code} Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )

    # Publishes the NAV of a fund for one day.
    def publish_nav(self, fund, nav_per_unit, nav_date=NAV_DATE):
        return FundNav.objects.create(
            fund=fund,
            nav_date=nav_date,
            nav_per_unit=Decimal(nav_per_unit),
            status=FundNav.Status.PUBLISHED,
        )

    # Creates an invented client.
    def add_client(self, username):
        return get_user_model().objects.create_user(username=username)

    # Saves a pending request made on a day, at a time on the clock in Dar es Salaam.
    def subscribe(self, client, fund, amount, day=NAV_DATE, at=NOON):
        return self.subscribe_at(client, fund, amount, datetime.combine(day, at, DAR_ES_SALAAM))

    # Saves a pending request made at an exact moment.
    def subscribe_at(self, client, fund, amount, made_at):
        subscription = Subscription.objects.create(
            client=client, fund=fund, amount=Decimal(amount), idempotency_key=str(uuid4())
        )
        Subscription.objects.filter(pk=subscription.pk).update(created_at=made_at)
        return subscription

    # The client must hold exactly these units of the fund, or have no holding for None.
    def assert_holds(self, client, fund, units):
        holdings = Holding.objects.filter(client=client, fund=fund)
        held = holdings.values_list("units", flat=True).first()
        self.assertEqual(held, None if units is None else Decimal(units))

    # The request must be settled at this NAV for these units.
    def assert_settled(self, subscription, nav, units):
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.SETTLED)
        self.assertEqual(subscription.nav, nav)
        self.assertEqual(subscription.units, Decimal(units))
        self.assertIsNotNone(subscription.settled_at)

    # The request must be untouched. The message names it when a test checks several.
    def assert_still_pending(self, subscription, message=None):
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.PENDING, message)
        self.assertIsNone(subscription.units)
        self.assertIsNone(subscription.nav)
        self.assertIsNone(subscription.settled_at)


# A NAV prices the requests of its own date and earlier, never later ones.
class NavDateTests(PricingScopeTestCase):
    def setUp(self):
        super().setUp()
        self.nav = self.publish_nav(self.icash, "1.6000")

    def test_request_made_the_day_after_the_nav_date_stays_pending(self):
        asha = self.add_client("asha")
        late = self.subscribe(asha, self.icash, "200000.00", day=DAY_AFTER)
        settled = price_pending_subscriptions(self.nav)
        self.assert_still_pending(late)
        self.assert_holds(asha, self.icash, None)
        self.assertEqual(settled, 0)

    def test_late_request_adds_nothing_to_units_the_client_already_holds(self):
        asha = self.add_client("asha")
        Holding.objects.create(client=asha, fund=self.icash, units=Decimal("500.0000"))
        late = self.subscribe(asha, self.icash, "200000.00", day=DAY_AFTER)
        price_pending_subscriptions(self.nav)
        self.assert_still_pending(late)
        self.assert_holds(asha, self.icash, "500.0000")

    def test_requests_made_on_the_nav_date_and_the_day_before_are_settled(self):
        asha, juma = self.add_client("asha"), self.add_client("juma")
        # 200,000 / 1.6 = 125,000 units and 400,000 / 1.6 = 250,000 units.
        same_day = self.subscribe(asha, self.icash, "200000.00", day=NAV_DATE)
        day_before = self.subscribe(juma, self.icash, "400000.00", day=DAY_BEFORE)
        settled = price_pending_subscriptions(self.nav)
        self.assert_settled(same_day, self.nav, "125000.0000")
        self.assert_settled(day_before, self.nav, "250000.0000")
        self.assert_holds(asha, self.icash, "125000.0000")
        self.assert_holds(juma, self.icash, "250000.0000")
        self.assertEqual(settled, 2)

    def test_late_request_is_priced_once_by_the_nav_of_its_own_day(self):
        asha = self.add_client("asha")
        on_time = self.subscribe(asha, self.icash, "200000.00", day=NAV_DATE)
        late = self.subscribe(asha, self.icash, "200000.00", day=DAY_AFTER)
        next_nav = self.publish_nav(self.icash, "1.2500", nav_date=DAY_AFTER)

        first_run = price_pending_subscriptions(self.nav)
        self.assert_still_pending(late)
        self.assert_holds(asha, self.icash, "125000.0000")
        self.assertEqual(first_run, 1)

        # 200,000 / 1.25 = 160,000 units, where the earlier NAV would give 125,000.
        self.assertEqual(price_pending_subscriptions(next_nav), 1)
        self.assert_settled(late, next_nav, "160000.0000")
        self.assert_holds(asha, self.icash, "285000.0000")

        self.assertEqual(price_pending_subscriptions(self.nav), 0)
        self.assertEqual(price_pending_subscriptions(next_nav), 0)
        self.assert_settled(on_time, self.nav, "125000.0000")
        self.assert_settled(late, next_nav, "160000.0000")
        self.assert_holds(asha, self.icash, "285000.0000")


# The day ends at midnight in Dar es Salaam, which is 21:00 in UTC.
class LocalMidnightTests(PricingScopeTestCase):
    # Prices requests made around the end of the NAV date and checks which are settled.
    def assert_day_ends_at_local_midnight(self, nav_date, next_day):
        nav = self.publish_nav(self.icash, "1.6000", nav_date=nav_date)
        in_time = [
            self.subscribe(self.add_client(f"in time {at}"), self.icash, "200000.00", nav_date, at)
            for at in (time(0, 0), time(23, 59, 59), time(23, 59, 59, 999999))
        ]
        # The first two are still on the NAV date in UTC, so the UTC date would settle them.
        too_late = [
            self.subscribe(self.add_client(f"late {at}"), self.icash, "200000.00", next_day, at)
            for at in (time(0, 0), time(2, 59, 59), time(3, 0))
        ]
        settled = price_pending_subscriptions(nav)
        for subscription in too_late:
            self.assert_still_pending(subscription, subscription.client.username)
            self.assert_holds(subscription.client, self.icash, None)
        for subscription in in_time:
            self.assert_settled(subscription, nav, "125000.0000")
            self.assert_holds(subscription.client, self.icash, "125000.0000")
        self.assertEqual(settled, 3)

    def test_ordinary_day_ends_at_local_midnight(self):
        self.assert_day_ends_at_local_midnight(date(2026, 3, 11), date(2026, 3, 12))

    def test_month_end_ends_at_local_midnight(self):
        self.assert_day_ends_at_local_midnight(date(2026, 4, 30), date(2026, 5, 1))

    def test_28_february_in_a_leap_year_ends_before_the_leap_day(self):
        self.assert_day_ends_at_local_midnight(date(2028, 2, 28), date(2028, 2, 29))

    def test_leap_day_ends_before_1_march(self):
        self.assert_day_ends_at_local_midnight(date(2028, 2, 29), date(2028, 3, 1))

    def test_day_changes_at_21_00_utc(self):
        nav = self.publish_nav(self.icash, "1.6000")
        asha, juma = self.add_client("asha"), self.add_client("juma")
        local_midnight = datetime(2026, 3, 11, 21, 0, tzinfo=UTC)
        next_day = self.subscribe_at(asha, self.icash, "200000.00", local_midnight)
        last_second = self.subscribe_at(
            juma, self.icash, "200000.00", local_midnight - timedelta(seconds=1)
        )
        price_pending_subscriptions(nav)
        self.assert_still_pending(next_day)
        self.assert_settled(last_second, nav, "125000.0000")


# A NAV prices the requests of its own fund only.
class FundTests(PricingScopeTestCase):
    def test_other_fund_keeps_its_pending_requests_and_gets_no_holding(self):
        nav = self.publish_nav(self.icash, "1.6000")
        asha, juma = self.add_client("asha"), self.add_client("juma")
        icash_request = self.subscribe(asha, self.icash, "200000.00")
        igrowth_request = self.subscribe(juma, self.igrowth, "300000.00")
        settled = price_pending_subscriptions(nav)
        self.assert_still_pending(igrowth_request)
        self.assert_holds(juma, self.igrowth, None)
        self.assert_holds(juma, self.icash, None)
        self.assert_settled(icash_request, nav, "125000.0000")
        self.assertEqual(settled, 1)

    def test_client_in_both_funds_is_credited_only_in_the_priced_fund(self):
        nav = self.publish_nav(self.icash, "1.6000")
        asha = self.add_client("asha")
        Holding.objects.create(client=asha, fund=self.icash, units=Decimal("1000.0000"))
        Holding.objects.create(client=asha, fund=self.igrowth, units=Decimal("70.0000"))
        icash_request = self.subscribe(asha, self.icash, "200000.00")
        igrowth_request = self.subscribe(asha, self.igrowth, "300000.00")
        settled = price_pending_subscriptions(nav)
        self.assert_still_pending(igrowth_request)
        self.assert_holds(asha, self.igrowth, "70.0000")
        self.assert_settled(icash_request, nav, "125000.0000")
        # 1,000 held before and 125,000 bought.
        self.assert_holds(asha, self.icash, "126000.0000")
        self.assertEqual(settled, 1)

    def test_two_funds_on_the_same_date_each_use_their_own_nav(self):
        icash_nav = self.publish_nav(self.icash, "1.6000")
        igrowth_nav = self.publish_nav(self.igrowth, "2.5000")
        asha = self.add_client("asha")
        # 200,000 / 1.6 = 125,000 units and 300,000 / 2.5 = 120,000 units.
        # The other fund's NAV would give 80,000 and 187,500.
        icash_request = self.subscribe(asha, self.icash, "200000.00")
        igrowth_request = self.subscribe(asha, self.igrowth, "300000.00")
        icash_settled = price_pending_subscriptions(icash_nav)
        igrowth_settled = price_pending_subscriptions(igrowth_nav)
        self.assert_settled(icash_request, icash_nav, "125000.0000")
        self.assert_settled(igrowth_request, igrowth_nav, "120000.0000")
        self.assert_holds(asha, self.icash, "125000.0000")
        self.assert_holds(asha, self.igrowth, "120000.0000")
        self.assertEqual((icash_settled, igrowth_settled), (1, 1))


# Staff price a fund with the command, which must follow the same rules.
class PriceSubscriptionsCommandTests(PricingScopeTestCase):
    # Runs the command as staff type it and returns what it prints.
    def run_command(self, fund_code, nav_date):
        printed = StringIO()
        call_command("price_subscriptions", "--fund", fund_code, "--date", nav_date, stdout=printed)
        return printed.getvalue().strip()

    def test_command_leaves_out_later_requests_and_counts_the_rest(self):
        nav = self.publish_nav(self.icash, "1.6000")
        asha, juma = self.add_client("asha"), self.add_client("juma")
        same_day = self.subscribe(asha, self.icash, "200000.00", at=time(23, 59, 59))
        day_before = self.subscribe(asha, self.icash, "400000.00", day=DAY_BEFORE)
        late = self.subscribe(juma, self.icash, "200000.00", day=DAY_AFTER, at=time(0, 0))
        printed = self.run_command("ICASH", "2026-03-11")
        self.assert_still_pending(late)
        self.assert_holds(juma, self.icash, None)
        self.assert_settled(same_day, nav, "125000.0000")
        self.assert_settled(day_before, nav, "250000.0000")
        self.assertEqual(printed, "Settled 2 subscription(s).")

    def test_command_leaves_out_the_other_fund_and_counts_the_rest(self):
        nav = self.publish_nav(self.icash, "1.6000")
        self.publish_nav(self.igrowth, "2.5000")
        asha = self.add_client("asha")
        icash_request = self.subscribe(asha, self.icash, "200000.00")
        igrowth_request = self.subscribe(asha, self.igrowth, "300000.00")
        printed = self.run_command("ICASH", "2026-03-11")
        self.assert_still_pending(igrowth_request)
        self.assert_holds(asha, self.igrowth, None)
        self.assert_settled(icash_request, nav, "125000.0000")
        self.assertEqual(printed, "Settled 1 subscription(s).")

    def test_command_never_borrows_the_nav_of_another_fund(self):
        self.publish_nav(self.igrowth, "2.5000")
        asha = self.add_client("asha")
        icash_request = self.subscribe(asha, self.icash, "200000.00")
        with self.assertRaisesMessage(CommandError, "No published NAV for that fund and date."):
            self.run_command("ICASH", "2026-03-11")
        self.assert_still_pending(icash_request)
        self.assert_holds(asha, self.icash, None)
