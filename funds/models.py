from django.db import models


class Fund(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    min_initial_amount = models.DecimalField(max_digits=18, decimal_places=2)
    min_subsequent_amount = models.DecimalField(max_digits=18, decimal_places=2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]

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
