# Checks what the public fund list and detail show, and that nobody can write through them.
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from funds.models import Fund

LIST_URL = "/api/v1/funds/"
DETAIL_URL = "/api/v1/funds/ICASH/"


# Opens a fund with the default maximum, one with a lowered maximum and a closed one.
class FundApiTests(APITestCase):
    # Clears the cache, so the request limit counts from zero in each test.
    def setUp(self):
        cache.clear()
        self.open_fund("ICASH")
        self.open_fund("IGROW", max_subscription_amount=Decimal("250000.50"))
        self.open_fund("ICLOSED", is_active=False)

    # Creates a fund whose two minimums differ, so mixed up amounts cannot pass.
    def open_fund(self, code, **values):
        return Fund.objects.create(
            code=code,
            name=f"{code} Fund",
            description="Practice fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
            **values,
        )

    # Reads the list, which comes in pages, and returns its funds by code.
    def listed_funds(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {fund["code"]: fund for fund in response.json()["results"]}

    # Reads the detail of one fund.
    def shown_fund(self, code):
        response = self.client.get(f"{LIST_URL}{code}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.json()

    # Tries every write with valid values, so only the method can be the reason for refusal.
    def assert_writes_are_refused(self):
        before = list(Fund.objects.values())
        fund = {
            "code": "INEW",
            "name": "New Fund",
            "description": "",
            "min_initial_amount": "5000.00",
            "min_subsequent_amount": "1000.00",
            "max_subscription_amount": "6000.00",
        }
        attempts = [
            ("post", LIST_URL, fund),
            ("put", DETAIL_URL, fund),
            ("patch", DETAIL_URL, {"max_subscription_amount": "200000.00"}),
            ("delete", DETAIL_URL, None),
        ]
        for method, url, body in attempts:
            with self.subTest(method=method):
                response = getattr(self.client, method)(url, body, format="json")
                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
                self.assertEqual(list(Fund.objects.values()), before)

    def test_list_shows_the_default_and_the_lowered_maximum(self):
        funds = self.listed_funds()
        self.assertEqual(funds["ICASH"].get("max_subscription_amount"), "1000000000.00")
        self.assertEqual(funds["IGROW"].get("max_subscription_amount"), "250000.50")

    def test_detail_shows_the_default_and_the_lowered_maximum(self):
        self.assertEqual(self.shown_fund("ICASH").get("max_subscription_amount"), "1000000000.00")
        self.assertEqual(self.shown_fund("IGROW").get("max_subscription_amount"), "250000.50")

    def test_changed_maximum_shows_on_the_next_request(self):
        self.listed_funds()
        self.shown_fund("ICASH")
        fund = Fund.objects.get(code="ICASH")
        fund.max_subscription_amount = Decimal("500000.00")
        fund.save()
        self.assertEqual(self.listed_funds()["ICASH"].get("max_subscription_amount"), "500000.00")
        self.assertEqual(self.shown_fund("ICASH").get("max_subscription_amount"), "500000.00")

    def test_list_and_detail_show_only_the_public_fields(self):
        expected = {
            "code": "ICASH",
            "name": "ICASH Fund",
            "description": "Practice fund",
            "min_initial_amount": "100000.00",
            "min_subsequent_amount": "10000.00",
            "max_subscription_amount": "1000000000.00",
        }
        self.assertEqual(self.listed_funds()["ICASH"], expected)
        self.assertEqual(self.shown_fund("ICASH"), expected)

    def test_closed_fund_is_not_listed_and_its_detail_answers_404(self):
        self.assertEqual(set(self.listed_funds()), {"ICASH", "IGROW"})
        response = self.client.get(f"{LIST_URL}ICLOSED/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_signed_out_visitor_cannot_write(self):
        self.assert_writes_are_refused()

    # The token is accepted, so the refusal is about the method and not the sign in.
    def test_signed_in_client_cannot_write(self):
        user = get_user_model().objects.create_user(username="client1")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
        self.assert_writes_are_refused()

    def test_list_uses_the_same_number_of_queries_for_one_fund_as_for_several(self):
        Fund.objects.filter(code="IGROW").update(is_active=False)
        with CaptureQueriesContext(connection) as for_one:
            self.assertEqual(len(self.listed_funds()), 1)
        Fund.objects.filter(code="IGROW").update(is_active=True)
        for n in range(5):
            self.open_fund(f"IFUND{n}")
        with CaptureQueriesContext(connection) as for_several:
            self.assertEqual(len(self.listed_funds()), 7)
        self.assertEqual(len(for_several), len(for_one))
