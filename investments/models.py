from decimal import Decimal

from django.conf import settings
from django.db import models

from funds.models import Fund, FundNav


class Holding(models.Model):
    """Units of one fund owned by one client. Changed only by the pricing service."""

    client = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="holdings"
    )
    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="holdings")
    units = models.DecimalField(max_digits=20, decimal_places=4, default=Decimal("0.0000"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["client", "fund"],
                name="unique_holding_per_client_fund",
            ),
        ]

    def __str__(self):
        return f"{self.client} {self.fund.code} {self.units}"


class Subscription(models.Model):
    """A client's request to invest an amount in a fund, priced later at a published NAV."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SETTLED = "settled", "Settled"
        FAILED = "failed", "Failed"

    client = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="subscriptions"
    )
    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="subscriptions")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    idempotency_key = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    nav = models.ForeignKey(
        FundNav, on_delete=models.PROTECT, null=True, blank=True, related_name="subscriptions"
    )
    units = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    # Filled by the model service after saving. Empty means "not scored yet".
    risk_score = models.FloatField(null=True, blank=True)
    risk_flagged = models.BooleanField(null=True, blank=True)
    risk_model_version = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["client", "idempotency_key"],
                name="unique_idempotency_key_per_client",
            ),
        ]

    def __str__(self):
        return f"{self.client} {self.fund.code} {self.amount} {self.status}"
