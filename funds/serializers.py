from rest_framework import serializers

from .models import Fund, FundNav


class FundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Fund
        fields = [
            "code",
            "name",
            "description",
            "min_initial_amount",
            "min_subsequent_amount",
            "max_subscription_amount",
        ]


class FundNavSerializer(serializers.ModelSerializer):
    fund_code = serializers.CharField(source="fund.code", read_only=True)

    class Meta:
        model = FundNav
        fields = ["fund_code", "nav_date", "nav_per_unit"]
