from django.db import IntegrityError, transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from config.metrics import SUBSCRIPTIONS_CREATED

from .models import Holding, Subscription
from .risk import score_subscription
from .serializers import SubscriptionCreateSerializer, SubscriptionSerializer

IDEMPOTENCY_HEADER = OpenApiParameter(
    name="Idempotency-Key",
    type=str,
    location=OpenApiParameter.HEADER,
    required=True,
    description="Unique value per subscription request, at most 64 characters.",
)


class SubscriptionViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """The signed-in client's subscriptions. Clients never see each other's records."""

    serializer_class = SubscriptionSerializer

    def get_queryset(self):
        return Subscription.objects.filter(client=self.request.user).select_related("fund")

    def get_serializer_class(self):
        if self.action == "create":
            return SubscriptionCreateSerializer
        return SubscriptionSerializer

    @extend_schema(
        parameters=[IDEMPOTENCY_HEADER],
        request=SubscriptionCreateSerializer,
        responses={201: SubscriptionSerializer, 200: SubscriptionSerializer},
    )
    def create(self, request, *args, **kwargs):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 64:
            return Response(
                {"detail": "Idempotency-Key header is required, at most 64 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = SubscriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fund = serializer.validated_data["fund"]
        amount = serializer.validated_data["amount"]

        existing = (
            Subscription.objects.filter(client=request.user, idempotency_key=key)
            .select_related("fund")
            .first()
        )
        if existing is not None:
            return self._replay(existing, fund, amount)

        if not fund.is_active:
            # The same words as for an unknown code, so the answer does not reveal the fund.
            message = serializer.fields["fund_code"].error_messages["does_not_exist"]
            message = message.format(slug_name="code", value=fund.code)
            raise ValidationError({"fund_code": [message]})

        has_holding = Holding.objects.filter(client=request.user, fund=fund).exists()
        minimum = fund.min_subsequent_amount if has_holding else fund.min_initial_amount
        if amount < minimum:
            raise ValidationError({"amount": f"The minimum for this fund is {minimum} TZS."})
        maximum = fund.max_subscription_amount
        if amount > maximum:
            raise ValidationError({"amount": f"The maximum for this fund is {maximum} TZS."})

        try:
            with transaction.atomic():
                subscription = Subscription.objects.create(
                    client=request.user, fund=fund, amount=amount, idempotency_key=key
                )
                # Count it only once the database has really saved it.
                transaction.on_commit(lambda: SUBSCRIPTIONS_CREATED.labels(fund.code).inc())
                # Ask the model service only after the money record is safely saved.
                # robust=True: an error in scoring is logged and never fails the request.
                transaction.on_commit(lambda: score_subscription(subscription.id), robust=True)
        except IntegrityError:
            existing = Subscription.objects.select_related("fund").get(
                client=request.user, idempotency_key=key
            )
            return self._replay(existing, fund, amount)

        return Response(SubscriptionSerializer(subscription).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _replay(existing, fund, amount):
        """Same key and same request returns the first result; a different request is refused."""
        if existing.fund_id != fund.id or existing.amount != amount:
            return Response(
                {"detail": "This Idempotency-Key was already used for a different request."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(SubscriptionSerializer(existing).data, status=status.HTTP_200_OK)
