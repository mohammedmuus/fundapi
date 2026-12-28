from django.core.management.base import BaseCommand, CommandError

from funds.models import FundNav
from investments.services.pricing import PricingIncomplete, price_pending_subscriptions


class Command(BaseCommand):
    help = "Settle pending subscriptions for a fund at its published NAV for a date."

    def add_arguments(self, parser):
        parser.add_argument("--fund", required=True, help="Fund code, for example ICASH")
        parser.add_argument("--date", required=True, help="NAV date as YYYY-MM-DD")

    def handle(self, *args, **options):
        try:
            nav = (
                FundNav.objects.using("default")
                .select_related("fund")
                .get(
                    fund__code=options["fund"],
                    nav_date=options["date"],
                    status=FundNav.Status.PUBLISHED,
                )
            )
        except FundNav.DoesNotExist as exc:
            raise CommandError("No published NAV for that fund and date.") from exc

        try:
            settled = price_pending_subscriptions(nav)
        except PricingIncomplete as incomplete:
            raise CommandError(str(incomplete)) from incomplete
        self.stdout.write(self.style.SUCCESS(f"Settled {settled} subscription(s)."))
