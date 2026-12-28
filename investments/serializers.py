from decimal import Decimal

from django.core.validators import ProhibitNullCharactersValidator
from rest_framework import serializers

from funds.models import Fund

from .models import Subscription


# Finds a fund by its code.
class FundCodeField(serializers.SlugRelatedField):
    # Refuses a NUL first, because field validators run only after the database lookup.
    def to_internal_value(self, data):
        ProhibitNullCharactersValidator()(data)
        return super().to_internal_value(data)


class SubscriptionCreateSerializer(serializers.Serializer):
    # Closed funds are found too, so that the view can answer a resend after the fund closed.
    # The API page shows a text input, because a dropdown would list them to every client.
    fund_code = FundCodeField(
        slug_field="code",
        queryset=Fund.objects.using("default"),
        source="fund",
        style={"base_template": "input.html"},
    )
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))


class SubscriptionSerializer(serializers.ModelSerializer):
    fund_code = serializers.CharField(source="fund.code", read_only=True)

    class Meta:
        model = Subscription
        fields = ["id", "fund_code", "amount", "status", "units", "created_at", "settled_at"]
        read_only_fields = fields
