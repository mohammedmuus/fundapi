# Checks that staff can look at a subscription in the admin but never save it.
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from funds.models import Fund, FundNav
from investments.admin import SubscriptionAdmin
from investments.models import Holding, Subscription
from investments.services import pricing


# Creates a pending subscription and signs in a superuser, because even a superuser must not save.
class SubscriptionAdminSetup:
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.nav = FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate(),
            nav_per_unit=Decimal("1.6000"),
            status=FundNav.Status.PUBLISHED,
        )
        self.subscription = Subscription.objects.create(
            client=get_user_model().objects.create_user(username="asha.mushi"),
            fund=self.fund,
            amount=Decimal("200000.00"),
            idempotency_key="k1",
        )
        self.list_url = reverse("admin:investments_subscription_changelist")
        self.page_url = reverse(
            "admin:investments_subscription_change", args=[self.subscription.pk]
        )
        self.client.force_login(get_user_model().objects.create_superuser(username="staff1"))


# What staff can see and do on the subscription list and page.
class SubscriptionAdminTests(SubscriptionAdminSetup, TestCase):
    def test_list_shows_the_amount(self):
        response = self.client.get(self.list_url)
        self.assertContains(response, "200000.00")

    def test_page_shows_the_amount_without_a_save_button(self):
        response = self.client.get(self.page_url)
        self.assertContains(response, "200000.00")
        self.assertNotContains(response, '<input type="submit"')

    def test_posted_save_is_forbidden(self):
        response = self.client.post(self.page_url, {"_save": "Save"})
        self.assertEqual(response.status_code, 403)


# Pricing settles the subscription while staff have its page open and press Save.
class SaveDuringPricingTests(SubscriptionAdminSetup, TransactionTestCase):
    # Prices the fund on this thread's own connection, as the real pricing job does.
    def run_pricing(self):
        try:
            return pricing.price_pending_subscriptions(self.nav)
        finally:
            connections.close_all()

    def test_save_does_not_undo_the_pricing(self):
        read_from_database = SubscriptionAdmin.get_object
        settled_counts = []

        # Django reads the row before it checks the right to change it, so pricing
        # runs during the request even when the request is then refused.
        def read_then_price(model_admin, *args, **kwargs):
            old_copy = read_from_database(model_admin, *args, **kwargs)
            settled_counts.append(pool.submit(self.run_pricing).result(timeout=10))
            return old_copy

        with (
            ThreadPoolExecutor(max_workers=1) as pool,
            mock.patch.object(SubscriptionAdmin, "get_object", read_then_price),
        ):
            self.client.post(self.page_url, {"_save": "Save"})
        self.assertEqual(settled_counts, [1])

        # The next run must find nothing left to price. 200,000 / 1.6 = 125,000 units.
        self.assertEqual(pricing.price_pending_subscriptions(self.nav), 0)
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, Subscription.Status.SETTLED)
        self.assertEqual(self.subscription.units, Decimal("125000.0000"))
        holding = Holding.objects.get(client=self.subscription.client, fund=self.fund)
        self.assertEqual(holding.units, Decimal("125000.0000"))
