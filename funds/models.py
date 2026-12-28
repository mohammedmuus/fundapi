from decimal import Decimal

from django.db import models

# The most any fund may accept in one subscription, in TZS.
SUBSCRIPTION_CEILING = Decimal("1000000000.00")


class Fund(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    min_initial_amount = models.DecimalField(max_digits=18, decimal_places=2)
    min_subsequent_amount = models.DecimalField(max_digits=18, decimal_places=2)
    max_subscription_amount = models.DecimalField(
        max_digits=18, decimal_places=2, default=SUBSCRIPTION_CEILING
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_subscription_amount__lte=SUBSCRIPTION_CEILING),
                name="fund_max_within_ceiling",
                violation_error_message=(
                    f"The maximum subscription cannot be above {SUBSCRIPTION_CEILING:,} TZS."
                ),
            ),
            models.CheckConstraint(
                condition=models.Q(max_subscription_amount__gte=models.F("min_initial_amount")),
                name="fund_max_covers_min_initial",
                violation_error_message=(
                    "The maximum subscription cannot be lower than the minimum initial amount."
                ),
            ),
            models.CheckConstraint(
                condition=models.Q(max_subscription_amount__gte=models.F("min_subsequent_amount")),
                name="fund_max_covers_min_subsequent",
                violation_error_message=(
                    "The maximum subscription cannot be lower than the minimum subsequent amount."
                ),
            ),
        ]

    def __str__(self):
        return f"{self.code} {self.name}"


class FundNav(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="navs")
    nav_date = models.DateField()
    nav_per_unit = models.DecimalField(max_digits=12, decimal_places=4)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-nav_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["fund", "nav_date"], name="unique_nav_per_fund_per_day"
            ),
        ]

    def __str__(self):
        return f"{self.fund.code} {self.nav_date} {self.nav_per_unit}"
