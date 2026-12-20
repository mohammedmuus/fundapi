import io

import sentry_sdk
from django.core.wsgi import get_wsgi_application
from django.http import HttpResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from sentry_sdk.transport import Transport

from config.sentry import init_sentry


class CaptureTransport(Transport):
    """Keeps events in memory instead of sending them to Sentry."""

    def __init__(self, options=None):
        super().__init__(options)
        self.events = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            event = item.get_event()
            if event is not None:
                self.events.append(event)


@csrf_exempt
def failing_view(request):
    account_number = request.POST["account"]
    if account_number:
        raise RuntimeError("payment provider timed out")
    return HttpResponse("ok")


urlpatterns = [path("boom/", failing_view)]


@override_settings(ROOT_URLCONF=__name__, DEBUG=False, ALLOWED_HOSTS=["testserver"])
class SentryPrivacyTests(SimpleTestCase):
    """Sends a request through the real WSGI handler, the same path Gunicorn uses."""

    def setUp(self):
        self.transport = CaptureTransport()
        init_sentry(
            dsn="https://publickey@example.invalid/1",
            environment="test",
            release="test-release",
            traces_sample_rate=0.0,
            transport=self.transport,
        )
        self.addCleanup(sentry_sdk.init)

    def capture_error(self):
        body = b"account=0150123456789&amount=150000"
        environ = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/boom/",
            "QUERY_STRING": "phone=0712345678",
            "SERVER_NAME": "testserver",
            "SERVER_PORT": "80",
            "HTTP_HOST": "testserver",
            "HTTP_AUTHORIZATION": "Token abc123",
            "HTTP_COOKIE": "sessionid=abc",
            "HTTP_USER_AGENT": "fundapi-test",
            "CONTENT_TYPE": "application/x-www-form-urlencoded",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "wsgi.url_scheme": "http",
            "wsgi.errors": io.StringIO(),
        }
        statuses = []
        get_wsgi_application()(environ, lambda status, headers: statuses.append(status))
        sentry_sdk.flush()
        self.assertEqual(statuses, ["500 Internal Server Error"])
        self.assertEqual(len(self.transport.events), 1)
        return self.transport.events[0]

    def test_error_is_reported_with_environment_and_release(self):
        event = self.capture_error()
        self.assertEqual(event["environment"], "test")
        self.assertEqual(event["release"], "test-release")
        self.assertIn("payment provider timed out", str(event["exception"]))

    def test_no_client_data_leaves_the_server(self):
        event = self.capture_error()
        request = event["request"]
        self.assertEqual(request["headers"]["User-Agent"], "fundapi-test")
        self.assertEqual(request["headers"]["Authorization"], "[Filtered]")
        self.assertEqual(request["headers"]["Cookie"], "[Filtered]")
        self.assertNotIn("data", request)
        self.assertNotIn("cookies", request)
        self.assertNotIn("user", event)
        self.assertNotIn("0150123456789", str(event))
        self.assertNotIn("0712345678", str(event))
        self.assertNotIn("150000", str(event))
