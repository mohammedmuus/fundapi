from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models, transaction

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
    nav_per_unit = models.DecimalField(
        max_digits=12, decimal_places=4, validators=[MinValueValidator(Decimal("0.0001"))]
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-nav_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["fund", "nav_date"], name="unique_nav_per_fund_per_day"
            ),
            models.CheckConstraint(
                condition=models.Q(nav_per_unit__gt=0),
                name="nav_above_zero",
                violation_error_message="The NAV per unit must be above zero.",
            ),
        ]

    def __str__(self):
        return f"{self.fund.code} {self.nav_date} {self.nav_per_unit}"

    # Saves a new or draft NAV, and refuses one that is already published.
    def save(self, *args, **kwargs):
        with transaction.atomic(using="default"):
            self._refuse_if_published()
            super().save(*args, **kwargs)

    # Deletes a draft NAV, and refuses one that is already published.
    def delete(self, *args, **kwargs):
        with transaction.atomic(using="default"):
            self._refuse_if_published()
            return super().delete(*args, **kwargs)

    # Locks the saved row and raises an error when it is published.
    def _refuse_if_published(self):
        if self.pk is None:
            return
        # The replica can be behind and this copy can be old, so the primary row decides.
        saved = FundNav.objects.using("default").select_for_update().filter(pk=self.pk)
        if saved.values_list("status", flat=True).first() == self.Status.PUBLISHED:
            raise ValueError("A published NAV cannot be changed or deleted.")
