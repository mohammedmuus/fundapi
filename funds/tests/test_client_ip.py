from django.test import RequestFactory, SimpleTestCase, override_settings
from rest_framework.throttling import AnonRateThrottle

from config.settings import REST_FRAMEWORK


class ClientIpTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def ident(self, **headers):
        request = self.factory.get("/api/v1/funds/", REMOTE_ADDR="10.0.0.5", **headers)
        return AnonRateThrottle().get_ident(request)

    @override_settings(REST_FRAMEWORK={**REST_FRAMEWORK, "NUM_PROXIES": 0})
    def test_without_proxy_a_forged_header_is_ignored(self):
        self.assertEqual(self.ident(HTTP_X_FORWARDED_FOR="1.2.3.4"), "10.0.0.5")

    @override_settings(REST_FRAMEWORK={**REST_FRAMEWORK, "NUM_PROXIES": 1})
    def test_behind_one_proxy_only_the_address_it_added_is_trusted(self):
        forged_then_real = "6.6.6.6, 41.59.1.20"
        self.assertEqual(self.ident(HTTP_X_FORWARDED_FOR=forged_then_real), "41.59.1.20")
