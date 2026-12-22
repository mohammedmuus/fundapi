"""Token endpoints for the mobile app, with a strict rate limit on sign-in."""

from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
)


class LoginView(TokenObtainPairView):
    """Username and password in, access and refresh tokens out."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class RefreshView(TokenRefreshView):
    """Old refresh token in, new access and refresh tokens out. The old one stops working."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class LogoutView(TokenBlacklistView):
    """Refresh token in. It is blacklisted, so it can never be used again."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"
