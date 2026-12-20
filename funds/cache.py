"""Cache keys and helpers for public fund data."""

from django.core.cache import cache

LATEST_NAV_TIMEOUT_SECONDS = 300


def latest_nav_key(fund_code: str) -> str:
    return f"funds:latest-nav:{fund_code}"


def clear_latest_nav(fund_code: str) -> None:
    cache.delete(latest_nav_key(fund_code))
