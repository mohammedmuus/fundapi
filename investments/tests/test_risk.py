from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from funds.models import Fund
from investments.models import Subscription
from investments.risk import score_subscription

SERVICE = {
    "ML_SERVICE_URL": "http://ml.test:8100",
    "ML_SERVICE_API_KEY": "k" * 64,
    "ML_SERVICE_TIMEOUT": 1.0,
    "ML_SERVICE_PAUSE_SECONDS": 30,
}


def service_answer(score=-0.12, flagged=True, version="20261221"):
    request = httpx.Request("POST", "http://ml.test:8100/score")
    body = {"score": score, "flagged": flagged, "model_version": version}
    return httpx.Response(200, json=body, request=request)


@override_settings(**SERVICE)
class RiskScoringTests(TestCase):
    def setUp(self):
        cache.clear()
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.user = get_user_model().objects.create_user(username="client1")
        for number, amount in enumerate(["200000", "300000", "250000"]):
            earlier = Subscription.objects.create(
                client=self.user,
                fund=self.fund,
                amount=Decimal(amount),
                idempotency_key=f"e{number}",
            )
            Subscription.objects.filter(pk=earlier.pk).update(
                created_at=timezone.now() - timedelta(days=10 - number)
            )
        self.subscription = Subscription.objects.create(
            client=self.user, fund=self.fund, amount=Decimal("9000000.00"), idempotency_key="new"
        )

    @mock.patch("investments.risk.httpx.post", return_value=service_answer())
    def test_result_is_stored(self, post):
        self.assertTrue(score_subscription(self.subscription.id))
        self.subscription.refresh_from_db()
        self.assertTrue(self.subscription.risk_flagged)
        self.assertEqual(self.subscription.risk_score, -0.12)
        self.assertEqual(self.subscription.risk_model_version, "20261221")

    @mock.patch("investments.risk.httpx.post", return_value=service_answer())
    def test_only_model_inputs_are_sent(self, post):
        score_subscription(self.subscription.id)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(set(payload), {"amount", "created_at", "prior_count", "prior_median"})
        self.assertEqual(payload["prior_count"], 3)
        self.assertEqual(payload["prior_median"], "250000.00")
        self.assertEqual(post.call_args.kwargs["headers"], {"X-API-Key": "k" * 64})
        self.assertEqual(post.call_args.kwargs["timeout"], 1.0)

    @mock.patch("investments.risk.httpx.post", side_effect=httpx.ConnectTimeout("slow"))
    def test_failure_leaves_it_unscored_and_pauses_calls(self, post):
        self.assertFalse(score_subscription(self.subscription.id))
        self.assertFalse(score_subscription(self.subscription.id))
        self.assertEqual(post.call_count, 1)
        self.subscription.refresh_from_db()
        self.assertIsNone(self.subscription.risk_score)

    @mock.patch("investments.risk.httpx.post")
    def test_unexpected_answer_is_treated_as_failure(self, post):
        post.return_value = httpx.Response(
            200, json={"oops": 1}, request=httpx.Request("POST", "http://ml.test:8100/score")
        )
        self.assertFalse(score_subscription(self.subscription.id))

    @override_settings(ML_SERVICE_URL="")
    @mock.patch("investments.risk.httpx.post")
    def test_switched_off_without_url(self, post):
        self.assertFalse(score_subscription(self.subscription.id))
        post.assert_not_called()

    @mock.patch("investments.risk.httpx.post", side_effect=httpx.ConnectError("down"))
    def test_subscription_still_created_when_service_is_down(self, post):
        client = APIClient()
        client.force_authenticate(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(
                "/api/v1/subscriptions/",
                {"fund_code": "ICASH", "amount": "150000.00"},
                format="json",
                HTTP_IDEMPOTENCY_KEY="while-ml-down",
            )
        self.assertEqual(response.status_code, 201)
        post.assert_called_once()

    @mock.patch("investments.risk.httpx.post", return_value=service_answer(0.2, False))
    def test_backfill_command_scores_unscored(self, post):
        out = StringIO()
        call_command("score_unscored_subscriptions", "--days", "30", stdout=out)
        self.assertIn("Scored 4 of 4", out.getvalue())
        self.assertFalse(Subscription.objects.filter(risk_score__isnull=True).exists())
