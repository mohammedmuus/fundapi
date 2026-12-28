import threading
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from funds.models import Fund, FundNav
from investments.models import Holding, Subscription
from investments.services.pricing import price_pending_subscriptions

URL = "/api/v1/subscriptions/"


class SubscriptionApiTests(APITestCase):
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.client_user = get_user_model().objects.create_user(username="client1")
        self.other_user = get_user_model().objects.create_user(username="client2")
        self.client.force_authenticate(self.client_user)

    def post(self, body, key="key-001"):
        headers = {"Idempotency-Key": key} if key else {}
        return self.client.post(URL, body, format="json", headers=headers)

    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        response = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_requires_idempotency_key(self):
        response = self.post({"fund_code": "ICASH", "amount": "250000.00"}, key=None)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Subscription.objects.count(), 0)

    def test_rejects_amount_below_initial_minimum(self):
        response = self.post({"fund_code": "ICASH", "amount": "50000.00"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("amount", response.data)

    def test_uses_subsequent_minimum_when_client_already_holds_units(self):
        Holding.objects.create(client=self.client_user, fund=self.fund, units=Decimal("10"))
        response = self.post({"fund_code": "ICASH", "amount": "20000.00"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_creates_pending_subscription(self):
        response = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["amount"], "250000.00")

    def test_same_key_same_request_returns_first_result(self):
        first = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        second = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(Subscription.objects.count(), 1)

    def test_same_key_different_request_is_refused(self):
        self.post({"fund_code": "ICASH", "amount": "250000.00"})
        response = self.post({"fund_code": "ICASH", "amount": "300000.00"})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Subscription.objects.count(), 1)

    def test_accepts_exactly_the_maximum_amount(self):
        response = self.post({"fund_code": "ICASH", "amount": "1000000000.00"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Subscription.objects.get().amount, Decimal("1000000000.00"))

    def test_rejects_first_subscription_one_cent_above_the_maximum(self):
        response = self.post({"fund_code": "ICASH", "amount": "1000000000.01"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("amount", response.data)
        self.assertEqual(Subscription.objects.count(), 0)

    def test_maximum_also_applies_when_client_already_holds_units(self):
        Holding.objects.create(client=self.client_user, fund=self.fund, units=Decimal("10"))
        response = self.post({"fund_code": "ICASH", "amount": "1000000000.01"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("amount", response.data)
        self.assertEqual(Subscription.objects.count(), 0)

    def test_lower_maximum_applies_only_to_its_own_fund(self):
        Fund.objects.create(
            code="IGROWTH",
            name="iGrowth Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        Fund.objects.filter(code="ICASH").update(max_subscription_amount=Decimal("500000.00"))
        at_maximum = self.post({"fund_code": "ICASH", "amount": "500000.00"}, key="key-001")
        self.assertEqual(at_maximum.status_code, status.HTTP_201_CREATED)
        above = self.post({"fund_code": "ICASH", "amount": "500000.01"}, key="key-002")
        self.assertEqual(above.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("amount", above.data)
        other_fund = self.post({"fund_code": "IGROWTH", "amount": "500000.01"}, key="key-003")
        self.assertEqual(other_fund.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            set(Subscription.objects.values_list("fund__code", "amount")),
            {("ICASH", Decimal("500000.00")), ("IGROWTH", Decimal("500000.01"))},
        )

    def test_list_shows_only_own_subscriptions(self):
        Subscription.objects.create(
            client=self.other_user, fund=self.fund, amount=Decimal("500000.00"), idempotency_key="x"
        )
        self.post({"fund_code": "ICASH", "amount": "250000.00"})
        response = self.client.get(URL)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["amount"], "250000.00")

    # A client who lost the first answer must still get it after the fund closed.
    def test_resend_after_the_fund_closed_returns_the_first_result(self):
        first = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        Fund.objects.filter(code="ICASH").update(is_active=False)
        second = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.json(), first.json())
        self.assertEqual(Subscription.objects.count(), 1)

    # The new limit is for new requests, not for one already accepted.
    def test_resend_after_the_maximum_was_lowered_returns_the_first_result(self):
        first = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        Fund.objects.filter(code="ICASH").update(max_subscription_amount=Decimal("200000.00"))
        second = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(Subscription.objects.count(), 1)

    # Closing the fund must not hide that the key was used for another amount.
    def test_same_key_different_amount_after_the_fund_closed_is_refused(self):
        self.post({"fund_code": "ICASH", "amount": "250000.00"})
        Fund.objects.filter(code="ICASH").update(is_active=False)
        response = self.post({"fund_code": "ICASH", "amount": "300000.00"})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Subscription.objects.get().amount, Decimal("250000.00"))

    # The refusal must not tell which fund, amount or record the key was used for.
    def test_same_key_for_another_fund_after_the_first_closed_is_refused(self):
        Fund.objects.create(
            code="IGROWTH",
            name="iGrowth Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.post({"fund_code": "ICASH", "amount": "250000.00"})
        Fund.objects.filter(code="ICASH").update(is_active=False)
        response = self.post({"fund_code": "IGROWTH", "amount": "250000.00"})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(list(response.data), ["detail"])
        self.assertNotRegex(str(response.data["detail"]), r"(?i)icash|pending|\d")
        self.assertEqual(Subscription.objects.get().fund, self.fund)

    # The answer does not reveal that a closed fund exists.
    def test_new_key_on_a_closed_fund_is_refused_like_an_unknown_fund(self):
        Fund.objects.filter(code="ICASH").update(is_active=False)
        closed = self.post({"fund_code": "ICASH", "amount": "250000.00"}, key="key-001")
        unknown = self.post({"fund_code": "NOFUND", "amount": "250000.00"}, key="key-002")
        self.assertEqual(closed.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unknown.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(list(closed.data), ["fund_code"])
        self.assertEqual(
            str(closed.data["fund_code"][0]),
            str(unknown.data["fund_code"][0]).replace("NOFUND", "ICASH"),
        )
        self.assertEqual(Subscription.objects.count(), 0)

    # A key belongs to one client, so it never opens another client's record.
    def test_other_client_with_the_same_key_after_the_fund_closed_gets_only_the_error(self):
        self.post({"fund_code": "ICASH", "amount": "250000.00"})
        Fund.objects.filter(code="ICASH").update(is_active=False)
        self.client.force_authenticate(self.other_user)
        response = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(list(response.data), ["fund_code"])
        self.assertEqual(Subscription.objects.get().client, self.client_user)

    # PostgreSQL cannot hold a NUL, so the code must be refused before it is looked up.
    def test_nul_in_the_fund_code_is_refused(self):
        self.client.raise_request_exception = False
        for code in ("\u0000", "ICASH\u0000", "IC\u0000ASH"):
            with self.subTest(code=code):
                response = self.post({"fund_code": code, "amount": "250000.00"})
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(list(response.data), ["fund_code"])
                self.assertEqual(Subscription.objects.count(), 0)

    # The form on the API page must not list funds, because that reveals the closed ones.
    def test_api_page_does_not_show_closed_funds(self):
        Fund.objects.create(
            code="ZQXCLOSED",
            name="Zanzibar Quartz Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
            is_active=False,
        )
        response = self.client.get(URL, {"format": "api"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        page = response.content.decode()
        self.assertNotIn("ZQXCLOSED", page)
        self.assertNotIn("Zanzibar Quartz Fund", page)
        self.assertRegex(page, r'<input[^>]*\bname="fund_code"')

    # 250,000 TZS at a NAV of 1.2500 buys 200,000 units, once.
    def test_resend_after_pricing_returns_the_settled_result(self):
        first = self.post({"fund_code": "ICASH", "amount": "250000.00"})
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        nav = FundNav.objects.create(
            fund=self.fund,
            nav_date=timezone.localdate(),
            nav_per_unit=Decimal("1.2500"),
            status=FundNav.Status.PUBLISHED,
        )
        self.assertEqual(price_pending_subscriptions(nav), 1)
        Fund.objects.filter(code="ICASH").update(is_active=False)
        second = self.post({"fund_code": "ICASH", "amount": "250000"})
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(second.data["status"], "settled")
        self.assertEqual(second.data["units"], "200000.0000")
        self.assertEqual(Subscription.objects.count(), 1)
        holding = Holding.objects.get(client=self.client_user, fund=self.fund)
        self.assertEqual(holding.units, Decimal("200000.0000"))


# A phone on a bad network sends the same request twice at the same moment.
@override_settings(ML_SERVICE_URL="")
class SameRequestTwiceAtOnceTests(TransactionTestCase):
    # Seconds before a stuck step is given up, so the test fails and never hangs.
    TIMEOUT = 10

    # Creates one fund and client, and the barrier where the two requests meet.
    def setUp(self):
        Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.client_user = get_user_model().objects.create_user(username="client1")
        self.both_saving = threading.Barrier(2, timeout=self.TIMEOUT)
        self.real_save = Subscription.save
        self.refused_saves = []
        self.answers = []
        self.errors = []

    # Holds each insert until both requests have found no earlier record and want to save.
    def save_when_both_are_ready(self, subscription, *args, **kwargs):
        self.both_saving.wait()
        try:
            return self.real_save(subscription, *args, **kwargs)
        except IntegrityError as error:
            self.refused_saves.append(error)
            raise

    # Sends the request on this thread's own connection and keeps the answer or the error.
    def send_request(self):
        try:
            client = APIClient()
            client.force_authenticate(self.client_user)
            response = client.post(
                URL,
                {"fund_code": "ICASH", "amount": "250000.00"},
                format="json",
                headers={"Idempotency-Key": "key-001"},
            )
            self.answers.append((response.status_code, response.json()))
        except Exception as error:
            self.errors.append(error)
        finally:
            connections.close_all()

    # The database refuses the second insert, and that request gets the first result.
    def test_two_identical_requests_together_save_one_and_answer_both(self):
        # A plain function is needed, so that Django passes the subscription being saved.
        def save(subscription, *args, **kwargs):
            return self.save_when_both_are_ready(subscription, *args, **kwargs)

        threads = [threading.Thread(target=self.send_request, daemon=True) for _ in range(2)]
        with (
            mock.patch.object(Subscription, "save", save),
            mock.patch("investments.risk.httpx.post") as model_service,
        ):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(self.TIMEOUT * 3)
        self.assertFalse(any(thread.is_alive() for thread in threads), "A request is stuck.")
        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.refused_saves), 1, "The two requests never met at the insert.")
        self.assertCountEqual(
            [status_code for status_code, _ in self.answers],
            [status.HTTP_201_CREATED, status.HTTP_200_OK],
        )
        saved = Subscription.objects.get()
        self.assertEqual([body["id"] for _, body in self.answers], [saved.id, saved.id])
        model_service.assert_not_called()
