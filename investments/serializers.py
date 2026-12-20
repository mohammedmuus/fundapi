from decimal import Decimal

from rest_framework import serializers

from funds.models import Fund

from .models import Subscription


class SubscriptionCreateSerializer(serializers.Serializer):
    fund_code = serializers.SlugRelatedField(
        slug_field="code",
        queryset=Fund.objects.using("default").filter(is_active=True),
        source="fund",
    )
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))


class SubscriptionSerializer(serializers.ModelSerializer):
    fund_code = serializers.CharField(source="fund.code", read_only=True)

    class Meta:
        model = Subscription
        fields = ["id", "fund_code", "amount", "status", "units", "created_at", "settled_at"]
        read_only_fields = fields
