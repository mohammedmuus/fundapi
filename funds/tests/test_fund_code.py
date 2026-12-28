# Checks fund codes in the address that no fund can have.
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from rest_framework import status

from funds.models import Fund


# A NUL character cannot be stored in PostgreSQL, so such a code is simply unknown.
class NulInFundCodeTests(TestCase):
    # Opens one real fund, and lets a server error show as a 500 answer.
    def setUp(self):
        cache.clear()
        Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.client.raise_request_exception = False

    # The detail page treats the code like any unknown fund.
    def test_detail_page_answers_404_for_nul_in_the_code(self):
        for code in ("%00", "ICASH%00", "IC%00ASH"):
            with self.subTest(code=code):
                response = self.client.get(f"/api/v1/funds/{code}/")
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # The NAV page has its own cache lookup before the fund is read.
    def test_nav_page_answers_404_for_nul_in_the_code(self):
        for code in ("%00", "ICASH%00", "IC%00ASH"):
            with self.subTest(code=code):
                response = self.client.get(f"/api/v1/funds/{code}/nav/")
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
