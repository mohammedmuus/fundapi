"""Clear cached fund data whenever the underlying rows change."""

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .cache import clear_latest_nav
from .models import Fund, FundNav


@receiver([post_save, post_delete], sender=FundNav)
def clear_cached_nav_on_nav_change(sender, instance, **kwargs):
    fund_code = instance.fund.code
    transaction.on_commit(lambda: clear_latest_nav(fund_code))


@receiver([post_save, post_delete], sender=Fund)
def clear_cached_nav_on_fund_change(sender, instance, **kwargs):
    fund_code = instance.code
    transaction.on_commit(lambda: clear_latest_nav(fund_code))
