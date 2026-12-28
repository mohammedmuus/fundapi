from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from funds.models import Fund
from investments.models import Holding, Subscription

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
