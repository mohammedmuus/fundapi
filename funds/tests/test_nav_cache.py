from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from funds.cache import latest_nav_key
from funds.models import Fund, FundNav

URL = "/api/v1/funds/ICASH/nav/"


class LatestNavCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.today = timezone.localdate()
        with self.captureOnCommitCallbacks(execute=True):
            FundNav.objects.create(
                fund=self.fund,
                nav_date=self.today - timezone.timedelta(days=1),
                nav_per_unit=Decimal("1.4801"),
                status=FundNav.Status.PUBLISHED,
            )

    def test_first_request_fills_the_cache(self):
        response = self.client.get(URL)
        self.assertEqual(response.data["nav_per_unit"], "1.4801")
        self.assertEqual(cache.get(latest_nav_key("ICASH"))["nav_per_unit"], "1.4801")

    def test_cached_value_is_served_without_reading_the_database(self):
        self.client.get(URL)
        with self.assertNumQueries(0):
            response = self.client.get(URL)
        self.assertEqual(response.data["nav_per_unit"], "1.4801")

    def test_publishing_a_new_nav_clears_the_cache(self):
        self.client.get(URL)
        with self.captureOnCommitCallbacks(execute=True):
            FundNav.objects.create(
                fund=self.fund,
                nav_date=self.today,
                nav_per_unit=Decimal("1.4823"),
                status=FundNav.Status.PUBLISHED,
            )
        response = self.client.get(URL)
        self.assertEqual(response.data["nav_per_unit"], "1.4823")
