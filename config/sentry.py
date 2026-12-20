"""Error reporting to Sentry. Switched on only when SENTRY_DSN is set.

Client data must never leave our servers, so Sentry receives no request bodies,
no cookies, no query strings, no user details, no SQL values and no local variables
from stack frames.
"""

import sentry_sdk
from sentry_sdk.integrations.django import DjangoIntegration

SAFE_REQUEST_HEADERS = ["user-agent", "content-type", "accept", "x-forwarded-proto"]


def init_sentry(dsn, environment, release, traces_sample_rate, transport=None):
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release or None,
        integrations=[DjangoIntegration()],
        traces_sample_rate=traces_sample_rate,
        transport=transport,
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "allowlist", "terms": SAFE_REQUEST_HEADERS}},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "database_query_data": False,
            "stack_frame_variables": False,
        },
    )
