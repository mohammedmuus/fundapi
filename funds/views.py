from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .cache import LATEST_NAV_TIMEOUT_SECONDS, latest_nav_key
from .models import Fund, FundNav
from .serializers import FundNavSerializer, FundSerializer


class FundViewSet(viewsets.ReadOnlyModelViewSet):
    """Public list and detail of active funds, looked up by fund code."""

    queryset = Fund.objects.filter(is_active=True)
    serializer_class = FundSerializer
    permission_classes = [AllowAny]
    lookup_field = "code"
    # The router's default without NUL, which PostgreSQL cannot look up.
    lookup_value_regex = r"[^/.\x00]+"

    @extend_schema(responses=FundNavSerializer)
    @action(detail=True, methods=["get"])
    def nav(self, request, code=None):
        """Latest published NAV for the fund, cached until a NAV or the fund changes."""
        key = latest_nav_key(code)
        data = cache.get(key)
        if data is None:
            fund = self.get_object()
            latest = fund.navs.filter(status=FundNav.Status.PUBLISHED).first()
            if latest is None:
                raise NotFound("No published NAV for this fund yet.")
            data = dict(FundNavSerializer(latest).data)
            cache.set(key, data, LATEST_NAV_TIMEOUT_SECONDS)
        return Response(data)
