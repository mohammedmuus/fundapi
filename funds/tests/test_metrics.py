import secrets

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from prometheus_client import REGISTRY
from rest_framework.test import APIClient

from funds.models import Fund

METRICS_TOKEN = secrets.token_hex(16)


def sample(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


@override_settings(METRICS_TOKEN=METRICS_TOKEN)
class MetricsTests(TestCase):
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount="100000.00",
            min_subsequent_amount="10000.00",
        )

    def test_metrics_need_the_token(self):
        self.assertEqual(self.client.get("/metrics/").status_code, 404)
        wrong = self.client.get("/metrics/", HTTP_AUTHORIZATION="Bearer wrong")
        self.assertEqual(wrong.status_code, 404)
        right = self.client.get("/metrics/", HTTP_AUTHORIZATION=f"Bearer {METRICS_TOKEN}")
        self.assertEqual(right.status_code, 200)
        self.assertIn(b"fundapi_http_requests_total", right.content)

    @override_settings(METRICS_TOKEN="")
    def test_metrics_are_off_without_a_token(self):
        response = self.client.get("/metrics/", HTTP_AUTHORIZATION="Bearer ")
        self.assertEqual(response.status_code, 404)

    def test_requests_are_counted_by_url_pattern_not_raw_path(self):
        route = "api/v1/funds/"
        before = sample("fundapi_http_requests_total", method="GET", route=route, status="200")
        self.client.get("/api/v1/funds/")
        self.client.get("/api/v1/funds/?page=1")
        after = sample("fundapi_http_requests_total", method="GET", route=route, status="200")
        self.assertEqual(after - before, 2)

    def test_unknown_urls_share_one_label(self):
        before = sample(
            "fundapi_http_requests_total", method="GET", route="unmatched", status="404"
        )
        self.client.get("/no-such-page-1/")
        self.client.get("/no-such-page-2/")
        after = sample("fundapi_http_requests_total", method="GET", route="unmatched", status="404")
        self.assertEqual(after - before, 2)

    def test_saved_subscription_is_counted_after_commit(self):
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="client1"))
        before = sample("fundapi_subscriptions_created_total", fund="ICASH")
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(
                "/api/v1/subscriptions/",
                {"fund_code": "ICASH", "amount": "150000.00"},
                format="json",
                HTTP_IDEMPOTENCY_KEY="metrics-test-1",
            )
        self.assertEqual(response.status_code, 201)
        after = sample("fundapi_subscriptions_created_total", fund="ICASH")
        self.assertEqual(after - before, 1)
