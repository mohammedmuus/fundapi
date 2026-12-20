from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient


class SecurityHeadersTests(TestCase):
    def test_every_response_has_browser_hardening_headers(self):
        response = self.client.get("/api/v1/funds/")
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIn("camera=()", response["Permissions-Policy"])

    def test_signed_in_api_responses_are_never_cached(self):
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="client1"))
        response = client.get("/api/v1/subscriptions/")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_public_api_responses_may_be_cached(self):
        response = self.client.get("/api/v1/funds/")
        self.assertNotIn("no-store", response.get("Cache-Control", ""))
