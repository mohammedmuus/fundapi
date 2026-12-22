from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase

LOGIN = "/api/v1/auth/login/"
REFRESH = "/api/v1/auth/refresh/"
LOGOUT = "/api/v1/auth/logout/"
SUBSCRIPTIONS = "/api/v1/subscriptions/"
PASSWORD = "Practice-Only-Pass-91"  # noqa: S105 # nosec B105
WRONG_PASSWORD = "not-the-password"  # noqa: S105 # nosec B105


class TokenAuthTests(APITestCase):
    def setUp(self):
        cache.clear()
        get_user_model().objects.create_user(username="client1", password=PASSWORD)

    def login(self, password=PASSWORD):
        return self.client.post(LOGIN, {"username": "client1", "password": password}, format="json")

    def test_login_returns_access_and_refresh(self):
        response = self.login()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_wrong_password_is_rejected_without_detail(self):
        response = self.login(password=WRONG_PASSWORD)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access", response.data)

    def test_access_token_opens_protected_endpoint(self):
        access = self.login().data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.get(SUBSCRIPTIONS)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_no_token_gets_401(self):
        response = self.client.get(SUBSCRIPTIONS)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_basic_auth_is_switched_off(self):
        self.client.credentials(HTTP_AUTHORIZATION="Basic Y2xpZW50MTpQcmFjdGljZQ==")
        response = self.client.get(SUBSCRIPTIONS)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_rotates_and_old_refresh_stops_working(self):
        old_refresh = self.login().data["refresh"]
        first = self.client.post(REFRESH, {"refresh": old_refresh}, format="json")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertNotEqual(first.data["refresh"], old_refresh)
        again = self.client.post(REFRESH, {"refresh": old_refresh}, format="json")
        self.assertEqual(again.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_refresh(self):
        refresh = self.login().data["refresh"]
        out = self.client.post(LOGOUT, {"refresh": refresh}, format="json")
        self.assertEqual(out.status_code, status.HTTP_200_OK)
        again = self.client.post(REFRESH, {"refresh": refresh}, format="json")
        self.assertEqual(again.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_is_rate_limited(self):
        codes = [self.login(password=WRONG_PASSWORD).status_code for _ in range(11)]
        self.assertEqual(codes[-1], status.HTTP_429_TOO_MANY_REQUESTS)
