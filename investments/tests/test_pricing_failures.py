# Checks that a subscription that cannot be priced does not stop the others in its fund.
import re
import threading
import time
from decimal import Decimal, InvalidOperation
from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import (
    DataError,
    IntegrityError,
    OperationalError,
    connection,
    connections,
    transaction,
)
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from funds.models import Fund, FundNav
from investments.models import Holding, Subscription
from investments.services import pricing

# A holding this large has no room for more units, so the database refuses the credit.
FULL_HOLDING = Decimal("9999999999999999.0000")

# assertLogs puts the level and the logger before each message.
LOG_PREFIX = "WARNING:investments.services.pricing:"


# Creates the fund and its NAV, and the helpers that the test classes below share.
class PricingHelpers:
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.nav = self.publish_nav("1.6000")

    # Publishes a NAV dated today, or a number of days after it.
    def publish_nav(self, nav_per_unit, days_ahead=0):
        return FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate() + timezone.timedelta(days=days_ahead),
            nav_per_unit=Decimal(nav_per_unit),
            status=FundNav.Status.PUBLISHED,
        )

    # Saves a pending subscription for a new client, made the given number of minutes ago.
    def subscribe(self, username, amount, minutes_ago=0, **fields):
        client = get_user_model().objects.create_user(username=username)
        subscription = Subscription.objects.create(
            client=client,
            fund=self.fund,
            amount=Decimal(amount),
            idempotency_key="k1",
            **fields,
        )
        created_at = timezone.now() - timezone.timedelta(minutes=minutes_ago)
        Subscription.objects.filter(pk=subscription.pk).update(created_at=created_at)
        return subscription

    # Saves a pending subscription whose client has a full holding.
    def subscribe_with_full_holding(self, username, minutes_ago=0, **fields):
        subscription = self.subscribe(username, "100000.00", minutes_ago, **fields)
        Holding.objects.create(client=subscription.client, fund=self.fund, units=FULL_HOLDING)
        return subscription

    # Prices the fund and returns the PricingIncomplete error that the run must end with.
    def price_with_failures(self, nav=None):
        # assertRaises would look up the class first and hide what really stopped the run.
        try:
            settled = pricing.price_pending_subscriptions(nav or self.nav)
        except pricing.PricingIncomplete as incomplete:
            return incomplete
        self.fail(f"The run reported no failure and settled {settled}.")

    # Reads the units the client holds now, or None when there is no holding.
    def held_units(self, subscription):
        holdings = Holding.objects.filter(client=subscription.client, fund=self.fund)
        return holdings.values_list("units", flat=True).first()

    # The subscription must be settled and its client must hold exactly these units.
    def assert_settled(self, subscription, units):
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.SETTLED)
        self.assertEqual(subscription.units, Decimal(units))
        self.assertIsNotNone(subscription.nav_id)
        self.assertIsNotNone(subscription.settled_at)
        self.assertEqual(self.held_units(subscription), Decimal(units))

    # The subscription must be untouched and its client must hold what they held before.
    def assert_still_pending(self, subscription, held):
        subscription.refresh_from_db()
        self.assertEqual(subscription.status, Subscription.Status.PENDING)
        self.assertIsNone(subscription.units)
        self.assertIsNone(subscription.nav_id)
        self.assertIsNone(subscription.settled_at)
        self.assertEqual(self.held_units(subscription), held)


# The base for the tests below that need only one database connection.
class PricingFailureTestCase(PricingHelpers, TestCase):
    pass


# The place of the bad record in the run makes no difference. The newest is priced first.
class BadRecordPositionTests(PricingFailureTestCase):
    # Prices three subscriptions of different ages, where the one at bad_position is bad.
    def assert_others_settled(self, bad_position):
        bad = self.subscribe_with_full_holding("bad", minutes_ago=bad_position)
        first_place, second_place = [place for place in (1, 2, 3) if place != bad_position]
        # 200,000 / 1.6 = 125,000 units and 400,000 / 1.6 = 250,000 units.
        first_good = self.subscribe("good1", "200000.00", minutes_ago=first_place)
        second_good = self.subscribe("good2", "400000.00", minutes_ago=second_place)
        self.price_with_failures()
        self.assert_settled(first_good, "125000.0000")
        self.assert_settled(second_good, "250000.0000")
        self.assert_still_pending(bad, held=FULL_HOLDING)

    def test_bad_record_priced_first(self):
        self.assert_others_settled(bad_position=1)

    def test_bad_record_priced_in_the_middle(self):
        self.assert_others_settled(bad_position=2)

    def test_bad_record_priced_last(self):
        self.assert_others_settled(bad_position=3)


# Staff learn which subscriptions were left, from the error, the log and the command.
class FailureReportTests(PricingFailureTestCase):
    # Fixed ids cannot be mistaken for the settled count in a message.
    def setUp(self):
        super().setUp()
        self.first_bad = self.subscribe_with_full_holding("asha.mushi", minutes_ago=1, id=900001)
        self.good = self.subscribe("juma.kweka", "200000.00", minutes_ago=2, id=900002)
        self.second_bad = self.subscribe_with_full_holding("neema.lyimo", minutes_ago=3, id=900003)

    def test_error_has_the_settled_count_and_only_the_unpriced_ids(self):
        incomplete = self.price_with_failures()
        self.assertEqual(incomplete.settled, 1)
        self.assertCountEqual(incomplete.unpriced_ids, [900001, 900003])

    def test_log_has_only_the_id_and_error_class_of_each_unpriced_one(self):
        with self.assertLogs("investments", level="DEBUG") as logs:
            self.price_with_failures()
        # The output also holds any traceback, which would show the row's values.
        self.assertCountEqual(
            logs.output,
            [
                f"{LOG_PREFIX}Subscription 900001 not priced: DataError",
                f"{LOG_PREFIX}Subscription 900003 not priced: DataError",
            ],
        )

    def test_command_fails_with_the_count_and_ids_and_keeps_the_good_one(self):
        with self.assertRaises(CommandError) as failure:
            call_command(
                "price_subscriptions",
                fund="ICASH",
                date=self.nav.nav_date.isoformat(),
                stdout=StringIO(),
            )
        numbers = re.findall(r"\d+", str(failure.exception))
        self.assertIn("1", numbers)
        self.assertIn("900001", numbers)
        self.assertIn("900003", numbers)
        self.assertNotIn("900002", numbers)
        self.assert_settled(self.good, "125000.0000")


# An error after the holding was credited takes the credit back.
class ErrorAfterCreditTests(PricingFailureTestCase):
    # Raises the error when the bad subscription is saved, after its holding was credited.
    def assert_credit_undone(self, error):
        bad = self.subscribe("bad", "100000.00", minutes_ago=1)
        good = self.subscribe("good", "200000.00", minutes_ago=2)
        real_save = Subscription.save

        def save(subscription, *args, **kwargs):
            if subscription.pk == bad.pk:
                raise error
            return real_save(subscription, *args, **kwargs)

        with mock.patch.object(Subscription, "save", save):
            incomplete = self.price_with_failures()
        self.assertEqual(incomplete.unpriced_ids, [bad.pk])
        self.assert_still_pending(bad, held=None)
        self.assert_settled(good, "125000.0000")

    def test_data_error(self):
        self.assert_credit_undone(DataError("numeric field overflow"))

    def test_integrity_error(self):
        self.assert_credit_undone(IntegrityError("constraint failed"))

    def test_arithmetic_error(self):
        self.assert_credit_undone(InvalidOperation("cannot round"))

    def test_validation_error(self):
        self.assert_credit_undone(ValidationError("not valid"))


# Staff run the pricing again after a run that left something unpriced.
class SecondRunTests(PricingFailureTestCase):
    def setUp(self):
        super().setUp()
        self.bad = self.subscribe_with_full_holding("bad", minutes_ago=1)
        self.good = self.subscribe("good", "200000.00", minutes_ago=2)
        self.price_with_failures()

    def test_uncorrected_record_is_listed_again_and_nobody_is_credited_twice(self):
        incomplete = self.price_with_failures()
        self.assertEqual(incomplete.settled, 0)
        self.assertEqual(incomplete.unpriced_ids, [self.bad.pk])
        self.assert_settled(self.good, "125000.0000")

    def test_corrected_record_is_priced_and_nobody_is_credited_twice(self):
        Holding.objects.filter(client=self.bad.client).update(units=Decimal("0.0000"))
        self.assertEqual(pricing.price_pending_subscriptions(self.nav), 1)
        # 100,000 / 1.6 = 62,500 units.
        self.assert_settled(self.bad, "62500.0000")
        self.assert_settled(self.good, "125000.0000")


# The ceiling for every fund decides what is priced, not the fund's own maximum.
class AmountLimitTests(PricingFailureTestCase):
    def test_old_request_above_the_ceiling_stays_pending_and_is_listed(self):
        nav = self.publish_nav("1.0000", days_ahead=1)
        too_large = self.subscribe("large", "1000000000.01", minutes_ago=1)
        good = self.subscribe("good", "200000.00", minutes_ago=2)
        with self.assertLogs("investments", level="DEBUG") as logs:
            incomplete = self.price_with_failures(nav)
        self.assertEqual(
            logs.output,
            [f"{LOG_PREFIX}Subscription {too_large.pk} not priced: amount above the ceiling"],
        )
        self.assertEqual(incomplete.unpriced_ids, [too_large.pk])
        self.assert_still_pending(too_large, held=None)
        self.assert_settled(good, "200000.0000")

    def test_request_above_a_lowered_fund_maximum_is_priced(self):
        accepted = self.subscribe("early", "400000.00")
        self.fund.max_subscription_amount = Decimal("300000.00")
        self.fund.save()
        self.assertEqual(pricing.price_pending_subscriptions(self.nav), 1)
        self.assert_settled(accepted, "250000.0000")


# A lost database connection is not a bad record, so the run stops at once.
class LostConnectionTests(PricingFailureTestCase):
    def test_run_stops_and_keeps_what_was_settled(self):
        for number in (1, 2, 3):
            self.subscribe(f"client{number}", "200000.00", minutes_ago=number)
        real_save = Subscription.save
        saved_ids = []

        # The first subscription is saved and the connection is lost on the second.
        def save(subscription, *args, **kwargs):
            saved_ids.append(subscription.pk)
            if len(saved_ids) > 1:
                raise OperationalError("server closed the connection")
            return real_save(subscription, *args, **kwargs)

        with (
            mock.patch.object(Subscription, "save", save),
            self.assertRaises(OperationalError),
        ):
            pricing.price_pending_subscriptions(self.nav)
        self.assertEqual(len(saved_ids), 2)
        settled = Subscription.objects.get(status=Subscription.Status.SETTLED)
        self.assertEqual(settled.pk, saved_ids[0])
        self.assert_settled(settled, "125000.0000")
        self.assertEqual(Holding.objects.count(), 1)


# Two staff members, or a person and a scheduled job, price the same fund at the same moment.
class TwoRunsAtOnceTests(PricingHelpers, TransactionTestCase):
    # Seconds before a stuck step is given up, so the test fails and never hangs.
    TIMEOUT = 10

    def setUp(self):
        super().setUp()
        self.both_listed = threading.Barrier(2, timeout=self.TIMEOUT)
        self.both_calculating = threading.Event()
        self.may_credit = threading.Event()
        self.runs_past_barrier = set()
        self.runs_calculating = set()
        self.run_pids = []
        self.settled_counts = []
        self.errors = []

    # Starts a transaction, but holds each run's first one until both runs have their list.
    def atomic_after_both_listed(self):
        run = threading.get_ident()
        if run not in self.runs_past_barrier:
            self.runs_past_barrier.add(run)
            self.both_listed.wait()
        return transaction.atomic()

    # Calculates the units, but keeps the run between its status check and its credit.
    def calculate_units_when_allowed(self, amount, nav_per_unit):
        self.runs_calculating.add(threading.get_ident())
        if len(self.runs_calculating) == 2:
            self.both_calculating.set()
        if not self.may_credit.wait(self.TIMEOUT):
            raise TimeoutError("The run was never allowed to credit.")
        return self.real_calculate_units(amount, nav_per_unit)

    # Prices the fund on this thread's own connection and keeps the count or the error.
    def run_pricing(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('lock_timeout', %s, false)", [f"{self.TIMEOUT}s"])
                cursor.execute("SELECT pg_backend_pid()")
                self.run_pids.append(cursor.fetchone()[0])
            self.settled_counts.append(pricing.price_pending_subscriptions(self.nav))
        except Exception as error:
            self.errors.append(error)
        finally:
            connections.close_all()

    # Tells whether PostgreSQL has made one run wait for a lock that the other run holds.
    def one_run_waits_for_the_other(self):
        pids = list(self.run_pids)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM unnest(%s::int[]) AS run(pid)"
                " WHERE pg_blocking_pids(run.pid) && %s::int[])",
                [pids, pids],
            )
            return cursor.fetchone()[0]

    # Returns once one run waits for the other, or both are past the status check.
    def wait_until_the_runs_meet(self):
        give_up_at = time.monotonic() + self.TIMEOUT
        while not self.one_run_waits_for_the_other():
            if self.both_calculating.wait(0.02) or self.errors:
                return
            if time.monotonic() > give_up_at:
                self.fail("The two runs never met at the same subscription.")

    def test_two_runs_together_credit_each_client_once(self):
        # 200,000 / 1.6 = 125,000 units for each client.
        subscriptions = [
            self.subscribe("client1", "200000.00", minutes_ago=1),
            self.subscribe("client2", "200000.00", minutes_ago=2),
        ]
        self.real_calculate_units = pricing.calculate_units
        threads = [threading.Thread(target=self.run_pricing, daemon=True) for _ in range(2)]
        with (
            mock.patch.object(
                pricing, "transaction", SimpleNamespace(atomic=self.atomic_after_both_listed)
            ),
            mock.patch.object(pricing, "calculate_units", self.calculate_units_when_allowed),
        ):
            for thread in threads:
                thread.start()
            try:
                self.wait_until_the_runs_meet()
            finally:
                self.may_credit.set()
                for thread in threads:
                    thread.join(self.TIMEOUT * 3)
        self.assertFalse(any(thread.is_alive() for thread in threads), "A run is stuck.")
        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.settled_counts), 2)
        self.assertEqual(sum(self.settled_counts), 2)
        for subscription in subscriptions:
            self.assert_settled(subscription, "125000.0000")
